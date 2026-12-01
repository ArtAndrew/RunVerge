-- SPDX-License-Identifier: Elastic-2.0
-- Both task inboxes can page over waiting work without scanning closed tasks.
CREATE INDEX tasks_waiting_listing ON tasks(organization_id,created_at DESC,id DESC)
 WHERE status IN ('waiting_input','waiting_approval','blocked');
