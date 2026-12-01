// SPDX-License-Identifier: Elastic-2.0
package storage

import (
	"context"
	"encoding/json"
	"testing"

	"github.com/jackc/pgx/v5"
)

func TestAgentOutputFormatRecoveryIdentity(t *testing.T) {
	s, _ := recoveryAuthorStore(t)
	ctx := context.Background()
	tx, err := s.Pool.BeginTx(ctx, pgx.TxOptions{IsoLevel: pgx.RepeatableRead, AccessMode: pgx.ReadOnly})
	if err != nil {
		t.Fatal(err)
	}
	defer tx.Rollback(ctx)
	inventory, err := recoverySnapshotInventory(ctx, tx, s.runtimeSchema, true)
	if err != nil {
		t.Fatal(err)
	}
	b, err := json.Marshal(inventory)
	if err != nil {
		t.Fatal(err)
	}
	inventoryHash := Hash(b)
	schemaHash := EmbeddedSchemaSHA256()
	catalog, err := readRecoverySemanticCatalogProfile(ctx, tx, s.runtimeSchema, inventoryHash, schemaHash)
	if err != nil {
		t.Fatal(err)
	}
	b, err = json.Marshal(catalog)
	if err != nil {
		t.Fatal(err)
	}
	t.Logf("schema=%s inventory=%s catalog=%s", schemaHash, inventoryHash, Hash(b))
	if inventoryHash != recoverySnapshotInventorySHA256 || Hash(b) != recoverySemanticCatalogSHA256 {
		t.Fatal("catalogue changed")
	}
	if _, err := recoverySourceInventory(inventory, recoverySQL033Inventory); err != nil {
		t.Fatal(err)
	}
}
