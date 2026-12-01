// SPDX-License-Identifier: Elastic-2.0
package storage

import (
	"context"
	"encoding/json"
	"errors"
	"time"

	"agentplatform.local/platform/internal/domain"
	"github.com/jackc/pgx/v5"
)

// A multi-query material read is authorized at its first database snapshot,
// using current credential, membership and task scope in the same read-only
// transaction. A supplied historical Principal role is never read authority.
func (s *Store) beginMaterialRead(ctx context.Context, p domain.Principal, taskID string) (pgx.Tx, error) {
	tx, e := s.beginRuntimeTx(ctx, pgx.TxOptions{IsoLevel: pgx.RepeatableRead, AccessMode: pgx.ReadOnly})
	if e != nil {
		return nil, e
	}
	var id, org, role, kind string
	e = tx.QueryRow(ctx, authQuery(p), p.TokenHash, p.OrganizationID).Scan(&id, &org, &role, &kind)
	if e != nil {
		_ = tx.Rollback(ctx)
		if errors.Is(e, pgx.ErrNoRows) {
			return nil, domain.Unauthenticated
		}
		return nil, e
	}
	if id != p.ID || org != p.OrganizationID {
		_ = tx.Rollback(ctx)
		return nil, domain.Unauthenticated
	}
	if !domain.PrincipalHasPermission(domain.Principal{ID: id, OrganizationID: org, Role: role, Kind: kind}, "tasks.read") {
		_ = tx.Rollback(ctx)
		return nil, domain.Forbidden
	}
	var found string
	if e = tx.QueryRow(ctx, "SELECT id FROM tasks WHERE organization_id=$1 AND id=$2", org, taskID).Scan(&found); e != nil {
		_ = tx.Rollback(ctx)
		return nil, rowExists(e)
	}
	return tx, nil
}

// Project cutoff signals from the exact selected child versions. The signed-off
// coordinator manifest and the stored artifacts remain byte-for-byte unchanged.
const artifactColumns = `id,organization_id,task_id,name,media_type,content,version,created_at,
 CASE WHEN provenance->>'adapter'='team:coordinator' THEN provenance || jsonb_build_object(
   'output_limited_artifacts', COALESCE((
     SELECT jsonb_agg(m.selected_artifact_id ORDER BY m.ordinal)
       FROM task_candidates parent
       JOIN team_members m ON (m.organization_id,m.parent_run_id)=(parent.organization_id,parent.run_id)
       JOIN artifacts child ON (child.organization_id,child.task_id,child.id,child.version)=
           (m.organization_id,m.child_task_id,m.selected_artifact_id,m.selected_artifact_version)
      WHERE (parent.organization_id,parent.task_id,parent.artifact_id,parent.artifact_version)=
            (artifacts.organization_id,artifacts.task_id,artifacts.id,artifacts.version)
        AND parent.source='team' AND parent.run_id=artifacts.provenance->>'run_id'
        AND child.provenance->>'adapter'='model' AND child.provenance->>'finish_reason'='length'
   ),'[]'::jsonb)) ELSE provenance END`

func scanArtifact(row scanner) (v domain.Artifact, e error) {
	var provenance []byte
	if e = row.Scan(&v.ID, &v.OrganizationID, &v.TaskID, &v.Name, &v.MediaType, &v.Content, &v.Version, &v.CreatedAt, &provenance); e != nil {
		return v, rowExists(e)
	}
	e = json.Unmarshal(provenance, &v.Provenance)
	return v, e
}

func (s *Store) ArtifactVersion(ctx context.Context, p domain.Principal, taskID, id string, version int) (domain.Artifact, error) {
	if version < 1 {
		return domain.Artifact{}, domain.Err("invalid_request", "Некорректная версия артефакта", 400)
	}
	tx, e := s.beginMaterialRead(ctx, p, taskID)
	if e != nil {
		return domain.Artifact{}, e
	}
	defer tx.Rollback(ctx)
	v, e := scanArtifact(tx.QueryRow(ctx, "SELECT "+artifactColumns+" FROM artifacts WHERE organization_id=$1 AND task_id=$2 AND id=$3 AND version=$4", p.OrganizationID, taskID, id, version))
	if e != nil {
		return v, e
	}
	if v.Provenance["adapter"] == "model" {
		sources, err := modelDocumentSources(ctx, tx, v)
		if err != nil {
			return domain.Artifact{}, err
		}
		v.Provenance["model_document_sources"] = sources
	}
	return v, tx.Commit(ctx)
}

// Resolve only text reads actually included in this operation's stored input.
// The role check keeps user and assistant prose out of the nested JSON decoder.
func modelDocumentSources(ctx context.Context, tx pgx.Tx, artifact domain.Artifact) ([]map[string]string, error) {
	const query = `
		SELECT r.id, r.artifact_id, r.content_digest, e.id, cfg.profile->'tool'->>'name'
		FROM task_candidates answer
		JOIN model_turns t ON (t.organization_id,t.task_id,t.run_id,t.operation_id) =
			(answer.organization_id,answer.task_id,answer.run_id,answer.operation_id)
		CROSS JOIN LATERAL jsonb_array_elements(CASE WHEN t.ordinal > 1 THEN t.messages_json::jsonb ELSE '[]'::jsonb END)
			WITH ORDINALITY AS m(message,position)
		CROSS JOIN LATERAL (SELECT CASE WHEN m.message->>'role'='tool' THEN (m.message->>'content')::jsonb END AS body) q
		JOIN model_tool_proposals p ON p.organization_id=t.organization_id AND p.task_id=t.task_id AND p.run_id=t.run_id
			AND p.id=q.body->>'proposal_id' AND p.call_id=m.message->>'tool_call_id'
		JOIN tool_executions e ON e.organization_id=p.organization_id AND e.task_id=p.task_id AND e.run_id=p.run_id
			AND e.model_proposal_id=p.id AND e.id=q.body->>'execution_id'
		JOIN tool_outcome_receipts r ON r.organization_id=e.organization_id AND r.execution_id=e.id
			AND r.id=e.result_receipt_id AND r.intent_hash=e.intent_hash AND r.id=q.body->'receipt'->>'id'
			AND r.outcome='succeeded' AND r.method='registered_tool_response'
			AND r.content_digest=q.body->'receipt'->>'content_digest'
			AND r.content_digest=encode(sha256(convert_to(q.body->>'result','UTF8')),'hex')
		JOIN tool_connections cfg ON (cfg.organization_id,cfg.id,cfg.version,cfg.profile_digest) =
			(e.organization_id,e.tool_id,e.tool_version,e.tool_profile_digest)
		WHERE answer.organization_id=$1 AND answer.task_id=$2 AND answer.operation_id=$3 AND answer.source='model'
			AND answer.artifact_id=$4 AND answer.artifact_version=$5 AND answer.content_digest=$6
			AND cfg.profile->>'result_contract'='mcp_read_text_v1'
		ORDER BY m.position`
	rows, err := tx.Query(ctx, query, artifact.OrganizationID, artifact.TaskID, artifact.Provenance["operation_id"],
		artifact.ID, artifact.Version, Hash([]byte(artifact.Content)))
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	sources := []map[string]string{}
	for rows.Next() {
		var receipt, id, digest, execution, name string
		if err := rows.Scan(&receipt, &id, &digest, &execution, &name); err != nil {
			return nil, err
		}
		sources = append(sources, map[string]string{"receipt_id": receipt, "artifact_id": id, "content_digest": digest,
			"execution_id": execution, "tool_name": name})
	}
	return sources, rows.Err()
}

func (s *Store) ArtifactsPage(ctx context.Context, p domain.Principal, taskID, raw string, limit int) ([]domain.Artifact, string, error) {
	if limit < 1 || limit > 100 {
		return nil, "", domain.Err("invalid_request", "limit должен быть от 1 до 100", 400)
	}
	c, e := decodeCursor(raw)
	if e != nil {
		return nil, "", e
	}
	tx, e := s.beginMaterialRead(ctx, p, taskID)
	if e != nil {
		return nil, "", e
	}
	defer tx.Rollback(ctx)
	rows, e := tx.Query(ctx, "SELECT "+artifactColumns+" FROM artifacts WHERE organization_id=$1 AND task_id=$2 AND (created_at,id)<($3,$4) ORDER BY created_at DESC,id DESC LIMIT $5", p.OrganizationID, taskID, c.CreatedAt, c.ID, limit+1)
	if e != nil {
		return nil, "", e
	}
	result := []domain.Artifact{}
	var lastTime time.Time
	lastID := ""
	for rows.Next() {
		v, e := scanArtifact(rows)
		if e != nil {
			rows.Close()
			return nil, "", e
		}
		result = append(result, v)
		if len(result) <= limit {
			lastTime, lastID = v.CreatedAt, v.ID
		}
	}
	if e = rows.Err(); e != nil {
		rows.Close()
		return nil, "", e
	}
	rows.Close()
	next := ""
	if len(result) > limit {
		result = result[:limit]
		next = encodeCursor(lastTime, lastID)
	}
	return result, next, tx.Commit(ctx)
}
