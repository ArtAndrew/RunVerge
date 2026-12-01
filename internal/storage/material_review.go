// SPDX-License-Identifier: Elastic-2.0
package storage

import (
	"context"
	"errors"

	"agentplatform.local/platform/internal/domain"
	"github.com/jackc/pgx/v5"
)

func candidateExecutionStatusTx(ctx context.Context, tx pgx.Tx, candidate domain.TaskCandidate) (operation, run string, err error) {
	err = tx.QueryRow(ctx, `SELECT o.status,r.status FROM operations o
 JOIN runs r ON r.organization_id=o.organization_id AND r.task_id=o.task_id AND r.id=o.run_id
 WHERE o.organization_id=$1 AND o.task_id=$2 AND o.run_id=$3 AND o.id=$4`,
		candidate.OrganizationID, candidate.TaskID, candidate.RunID, candidate.OperationID).Scan(&operation, &run)
	return
}

// A returned result can enter review through a human-edited descendant. Its
// original run and operation stay closed throughout publication and review.
func candidateReviewableTx(ctx context.Context, tx pgx.Tx, task domain.Task, candidate domain.TaskCandidate) (ready, manual bool, err error) {
	operation, run, err := candidateExecutionStatusTx(ctx, tx, candidate)
	if errors.Is(err, pgx.ErrNoRows) {
		return false, false, nil
	}
	if err != nil {
		return false, false, err
	}
	if operation == "blocked" {
		return true, false, nil
	}
	if operation != "failed" || run != "failed" || candidate.Source != "material" || task.ParentID != "" {
		return false, false, nil
	}
	err = tx.QueryRow(ctx, `WITH RECURSIVE ancestors(id,parent_candidate_id,source,depth) AS (
 SELECT c.id,c.parent_candidate_id,c.source,1 FROM task_candidates c
 WHERE c.organization_id=$1 AND c.task_id=$2 AND c.run_id=$3 AND c.operation_id=$4 AND c.id=$5
 UNION ALL
 SELECT p.id,p.parent_candidate_id,p.source,a.depth+1 FROM ancestors a JOIN task_candidates p
 ON p.organization_id=$1 AND p.task_id=$2 AND p.run_id=$3 AND p.operation_id=$4 AND p.id=a.parent_candidate_id
 WHERE a.source='material' AND a.depth<$6
)
SELECT EXISTS(SELECT 1 FROM ancestors a JOIN task_decisions d ON d.organization_id=$1 AND d.task_id=$2
 AND d.run_id=$3 AND d.candidate_id=a.id WHERE d.decision='request_changes'
 AND d.method='authorized_user_decision' AND d.task_version_after<$7)`,
		candidate.OrganizationID, candidate.TaskID, candidate.RunID, candidate.OperationID, candidate.ParentCandidateID, domain.MaxMaterialPublications, task.Version).Scan(&ready)
	return ready, ready, err
}

func materialParentReviewableTx(ctx context.Context, tx pgx.Tx, task domain.Task, parent domain.TaskCandidate, returned bool) (bool, error) {
	if returned {
		operation, run, err := candidateExecutionStatusTx(ctx, tx, parent)
		if errors.Is(err, pgx.ErrNoRows) {
			return false, nil
		}
		if err != nil || operation != "failed" || run != "failed" {
			return false, err
		}
	} else {
		ready, _, err := candidateReviewableTx(ctx, tx, task, parent)
		if err != nil || !ready {
			return false, err
		}
	}
	var ready bool
	err := tx.QueryRow(ctx, `SELECT CASE WHEN $5 THEN EXISTS(SELECT 1 FROM task_decisions
 WHERE organization_id=$1 AND task_id=$2 AND run_id=$3 AND candidate_id=$4
 AND decision='request_changes' AND method='authorized_user_decision' AND task_version_after<=$6)
 ELSE NOT EXISTS(SELECT 1 FROM task_decisions WHERE organization_id=$1 AND candidate_id=$4) END`,
		parent.OrganizationID, parent.TaskID, parent.RunID, parent.ID, returned, task.Version).Scan(&ready)
	return ready, err
}
