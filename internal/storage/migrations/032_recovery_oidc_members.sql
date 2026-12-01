-- SPDX-License-Identifier: Elastic-2.0
-- One issuer/subject resolves globally. Verify every fresh member grant before
-- appending its one binding for this activation.
CREATE OR REPLACE FUNCTION recovery_oidc_rebinding_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE prior bigint; principal text; admitted text[];
BEGIN
 IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'SSO recovery binding is permanent' USING ERRCODE='55000'; END IF;
 PERFORM pg_catalog.pg_advisory_xact_lock(841932080,pg_catalog.hashtext(TG_TABLE_SCHEMA));
 SELECT generation,principal_id INTO prior,principal FROM recovery_oidc_rebindings
 WHERE issuer=NEW.issuer AND subject=NEW.subject ORDER BY generation DESC LIMIT 1;
 IF NOT FOUND THEN
  SELECT 0,principal_id INTO STRICT prior,principal FROM identity_mappings WHERE issuer=NEW.issuer AND subject=NEW.subject;
 END IF;
 SELECT a.organizations INTO admitted FROM recovery_work_admissions a JOIN runtime_recovery_control c
  ON c.singleton AND c.state='held' AND c.restore_id=a.restore_id AND c.installation_id=a.target_installation_id
  WHERE a.activation_id=NEW.activation_id
   AND a.database_oid=(SELECT oid FROM pg_catalog.pg_database WHERE datname=pg_catalog.current_database());
 IF SESSION_USER<>CURRENT_USER OR NOT EXISTS(SELECT 1 FROM pg_catalog.pg_roles WHERE rolname=SESSION_USER AND rolsuper)
 OR admitted IS NULL OR NOT (NEW.organization_id=ANY(admitted))
 OR NOT EXISTS(SELECT 1 FROM principals p JOIN memberships m ON m.principal_id=p.id
  WHERE p.id=NEW.principal_id AND p.active AND p.kind='human' AND m.organization_id=NEW.organization_id)
 OR NEW.previous_principal_id IS DISTINCT FROM principal OR NEW.generation IS DISTINCT FROM prior+1
 OR NOT recovery_historical_principal(principal) OR recovery_historical_principal(NEW.principal_id)
 OR EXISTS(SELECT 1 FROM memberships m WHERE m.principal_id=NEW.principal_id AND (
  NOT m.active OR NOT (m.organization_id=ANY(admitted))
  OR NOT EXISTS(SELECT 1 FROM organizations o JOIN organization_login_policies q ON q.organization_id=o.id
   WHERE o.id=m.organization_id AND o.active AND (q.mode='mixed' OR (q.mode='oidc_required' AND q.oidc_issuer=NEW.issuer)))
  OR (m.role<>'owner' AND NOT (m.role='member' AND EXISTS(
   SELECT 1 FROM memberships historical JOIN principals p ON p.id=historical.principal_id
   JOIN identity_mappings i ON i.issuer=NEW.issuer AND i.subject=NEW.subject
   WHERE historical.organization_id=m.organization_id AND historical.principal_id=principal
    AND historical.active AND historical.role='member'
    AND p.active AND p.kind='human'
    AND recovery_is_historical('memberships',pg_catalog.jsonb_build_array(historical.organization_id,historical.principal_id))
    AND recovery_oidc_principal(i.issuer,i.subject,i.principal_id,i.active)=principal
  )))
 ))
 THEN RAISE EXCEPTION 'SSO recovery binding is outside the admitted scope' USING ERRCODE='55000'; END IF;
 RETURN NEW;
END $$;

DO $$
BEGIN
 EXECUTE pg_catalog.format('ALTER FUNCTION %I.recovery_oidc_rebinding_guard() SET search_path TO %I,pg_catalog,pg_temp',current_schema(),current_schema());
END $$;
