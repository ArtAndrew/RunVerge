// SPDX-License-Identifier: Elastic-2.0
package domain

import (
	"encoding/json"
	"strings"
)

// CompleteSupplierComparison checks the structure of the original model draft.
// A reviewer still needs to verify calculations and source quotations.
func CompleteSupplierComparison(content string) bool {
	var document map[string]json.RawMessage
	if json.Unmarshal([]byte(content), &document) != nil || len(document) != 2 {
		return false
	}
	var decision string
	var offers []map[string]*string
	if json.Unmarshal(document["decision"], &decision) != nil || strings.TrimSpace(decision) == "" ||
		json.Unmarshal(document["offers"], &offers) != nil || len(offers) == 0 {
		return false
	}
	for _, offer := range offers {
		if len(offer) != 4 || offer["missing"] == nil {
			return false
		}
		for _, field := range []string{"supplier", "calculation", "evidence"} {
			if offer[field] == nil || strings.TrimSpace(*offer[field]) == "" {
				return false
			}
		}
	}
	return true
}
