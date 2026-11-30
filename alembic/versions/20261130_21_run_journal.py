"""Keep a permanent, append-only record of workflow actions and state changes."""
from alembic import op

revision = "20261130_21"
down_revision = "20261130_20"
branch_labels = depends_on = None


def upgrade():
    op.execute("""
    CREATE TABLE run_journal (
        sequence bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        run_id uuid NOT NULL REFERENCES agent_runs(id),
        at timestamptz NOT NULL DEFAULT clock_timestamp(),
        kind text NOT NULL, step text NOT NULL, reason text NOT NULL,
        details jsonb NOT NULL DEFAULT '{}'
    );
    CREATE INDEX ix_run_journal_order ON run_journal(run_id,sequence);
    CREATE TRIGGER journal_immutable BEFORE UPDATE OR DELETE ON run_journal
      FOR EACH ROW EXECUTE FUNCTION prevent_application_event_change();
    CREATE TRIGGER journal_no_truncate BEFORE TRUNCATE ON run_journal
      FOR EACH STATEMENT EXECUTE FUNCTION prevent_application_event_change();

    CREATE FUNCTION journal_run_state() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE context jsonb;
    BEGIN
      IF TG_OP='INSERT' THEN
        SELECT jsonb_object_agg(key,value) INTO context FROM jsonb_each(coalesce(nullif(NEW.input,'null'),'{}'))
          WHERE key IN ('job_id','project_id','project_ids','repository_id','board_tokens','trigger','parent_run_id');
        INSERT INTO run_journal(run_id,kind,step,reason,details)
          VALUES(NEW.id,'Trigger',NEW.workflow_type,'Workflow created.',
                 jsonb_build_object('status',NEW.status,'input',coalesce(context,'{}')));
      ELSIF (OLD.status,OLD.current_node) IS DISTINCT FROM (NEW.status,NEW.current_node) THEN
        SELECT jsonb_object_agg(key,value) INTO context FROM jsonb_each(coalesce(nullif(NEW.output,'null'),'{}'))
          WHERE key IN ('processed','failed_boards','scanned','indexed','failed','index_failed',
            'resume_id','version','draft_format','profile_hash','job_hash','messages_added','messages_ignored','baseline_created');
        INSERT INTO run_journal(run_id,kind,step,reason,details)
          VALUES(NEW.id,'State',coalesce(NEW.current_node,NEW.workflow_type),'Recorded workflow transition.',
            jsonb_build_object('from',OLD.status,'status',NEW.status,'result',coalesce(context,'{}')));
      END IF;
      RETURN NEW;
    END $$;
    CREATE TRIGGER journal_state AFTER INSERT OR UPDATE ON agent_runs
      FOR EACH ROW EXECUTE FUNCTION journal_run_state();
    """)


def downgrade():
    op.execute("DROP TRIGGER journal_state ON agent_runs; DROP FUNCTION journal_run_state(); DROP TABLE run_journal")
