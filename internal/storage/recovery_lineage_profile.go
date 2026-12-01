// SPDX-License-Identifier: Elastic-2.0
package storage

import "encoding/json"

type recoveryLineageProfile struct{ Name, InventorySHA256, CatalogSHA256 string }

const recoveryLineageSQL031AdmittedProfile = "sql031-admitted-generation-v1"
const recoveryLineageSQL032AdmittedProfile = "sql032-admitted-generation-v1"
const recoveryLineageSQL033AdmittedProfile = "sql033-admitted-generation-v1"
const recoveryLineageSQL034AdmittedProfile = "sql034-admitted-generation-v1"
const recoveryLineageAdmittedProfile = "sql035-admitted-generation-v1"

func recoveryLineageIsAdmitted(name string) bool {
	return name == recoveryLineageSQL031AdmittedProfile || name == recoveryLineageSQL032AdmittedProfile || name == recoveryLineageSQL033AdmittedProfile || name == recoveryLineageSQL034AdmittedProfile || name == recoveryLineageAdmittedProfile
}

func recoveryLineageProfileByName(name string) (recoveryLineageProfile, error) {
	switch name {
	case "sql026-current-generation-v1":
		return recoveryLineageProfile{name, recoverySQL026Inventory, recoverySQL026Catalog}, nil
	case "sql027-current-generation-v1":
		return recoveryLineageProfile{name, recoverySQL027Inventory, recoverySQL027Catalog}, nil
	case "sql028-current-generation-v1":
		return recoveryLineageProfile{name, recoverySQL028Inventory, recoverySQL028Catalog}, nil
	case "sql029-current-generation-v1":
		return recoveryLineageProfile{name, recoverySQL028Inventory, recoverySQL029Catalog}, nil
	case "sql030-current-generation-v1":
		return recoveryLineageProfile{name, recoverySQL030Inventory, recoverySQL030Catalog}, nil
	case "sql031-current-generation-v1", recoveryLineageSQL031AdmittedProfile:
		return recoveryLineageProfile{name, recoverySQL031Inventory, recoverySQL031Catalog}, nil
	case "sql032-current-generation-v1", recoveryLineageSQL032AdmittedProfile:
		return recoveryLineageProfile{name, recoverySQL031Inventory, recoverySQL032Catalog}, nil
	case "sql033-current-generation-v1", recoveryLineageSQL033AdmittedProfile:
		return recoveryLineageProfile{name, recoverySQL033Inventory, recoverySQL033Catalog}, nil
	case "sql035-current-generation-v1", recoveryLineageAdmittedProfile:
		return recoveryLineageProfile{name, recoverySQL035Inventory, recoverySQL035Catalog}, nil
	case "sql034-current-generation-v1", recoveryLineageSQL034AdmittedProfile:
		return recoveryLineageProfile{name, recoverySQL033Inventory, recoverySQL034Catalog}, nil
	default:
		return recoveryLineageProfile{}, ErrRecoverySnapshotSchema
	}
}
func recoveryLineageCurrentProfile() (recoveryLineageProfile, error) {
	switch recoverySemanticCatalogSHA256 {
	case recoverySQL026Catalog:
		return recoveryLineageProfileByName("sql026-current-generation-v1")
	case recoverySQL027Catalog:
		return recoveryLineageProfileByName("sql027-current-generation-v1")
	case recoverySQL028Catalog:
		return recoveryLineageProfileByName("sql028-current-generation-v1")
	case recoverySQL029Catalog:
		return recoveryLineageProfileByName("sql029-current-generation-v1")
	case recoverySQL030Catalog:
		return recoveryLineageProfileByName("sql030-current-generation-v1")
	case recoverySQL031Catalog:
		return recoveryLineageProfileByName("sql031-current-generation-v1")
	case recoverySQL032Catalog:
		return recoveryLineageProfileByName("sql032-current-generation-v1")
	case recoverySQL033Catalog:
		return recoveryLineageProfileByName("sql033-current-generation-v1")
	case recoverySQL035Catalog:
		return recoveryLineageProfileByName("sql035-current-generation-v1")
	case recoverySQL034Catalog:
		return recoveryLineageProfileByName("sql034-current-generation-v1")
	default:
		return recoveryLineageProfile{}, ErrRecoverySnapshotSchema
	}
}

// Each generation retains its own exact layout. Projection to an older profile
// is for reading old bytes, never for exporting a new generation as an old one.
func recoveryLineageInventoryProfile(inventory RecoverySnapshotInventory, name string) (RecoverySnapshotInventory, error) {
	profile, err := recoveryLineageProfileByName(name)
	if err != nil {
		return RecoverySnapshotInventory{}, err
	}
	raw, err := json.Marshal(inventory)
	if err != nil {
		return RecoverySnapshotInventory{}, err
	}
	historical, err := recoverySourceInventoryProfile(inventory, profile.InventorySHA256, Hash(raw))
	if err != nil {
		return RecoverySnapshotInventory{}, err
	}
	out := RecoverySnapshotInventory{Tables: []RecoverySnapshotTable{}, Sequences: []RecoverySnapshotSequenceDefinition{}}
	for _, table := range historical.Tables {
		switch table.Name {
		case "recovery_import_receipts", "recovery_historical_rows", "recovery_evidence_batches", "recovery_evidence_chunks", "recovery_evidence_changes", "recovery_accounting_batches", "recovery_accounting_mutations", "recovery_accounting_applied", "recovery_usage_observations", "recovery_finance_statements":
			table.Exported = true
			out.Tables = append(out.Tables, table)
		case "recovery_work_admissions":
			if recoveryLineageIsAdmitted(name) {
				table.Exported = true
				out.Tables = append(out.Tables, table)
			}
		}
	}
	expected := 9
	switch name {
	case recoveryLineageSQL031AdmittedProfile, recoveryLineageSQL032AdmittedProfile, recoveryLineageSQL033AdmittedProfile, recoveryLineageSQL034AdmittedProfile, recoveryLineageAdmittedProfile:
		expected += 2
	case "sql030-current-generation-v1", "sql031-current-generation-v1", "sql032-current-generation-v1", "sql033-current-generation-v1", "sql034-current-generation-v1", "sql035-current-generation-v1":
		expected++
	}
	if len(out.Tables) != expected {
		return RecoverySnapshotInventory{}, ErrRecoverySnapshotSchema
	}
	return out, nil
}
