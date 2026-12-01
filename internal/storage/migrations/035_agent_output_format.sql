-- SPDX-License-Identifier: Elastic-2.0
ALTER TABLE agents ADD COLUMN output_format text NOT NULL DEFAULT ''
  CHECK (output_format IN ('', 'supplier_comparison_v1'));
