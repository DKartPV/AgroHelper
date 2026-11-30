BEGIN;

CREATE TABLE system.users (
    user_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    username VARCHAR(100) NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role VARCHAR(20) NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT chk_users_role
        CHECK (role IN ('admin', 'agronomist'))
);


CREATE TABLE system.import_batches (
    batch_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id BIGINT NOT NULL,
    source_name TEXT NOT NULL,
    source_type VARCHAR(30) NOT NULL,
    imported_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    status VARCHAR(20) NOT NULL DEFAULT 'pending',

    CONSTRAINT fk_batches_user
        FOREIGN KEY (user_id)
        REFERENCES system.users (user_id),

    CONSTRAINT chk_batches_source_type
        CHECK (source_type IN (
            'fields',
            'works',
            'materials',
            'weather'
        )),

    CONSTRAINT chk_batches_status
        CHECK (status IN (
            'pending',
            'processing',
            'completed',
            'partial',
            'failed'
        ))
);


CREATE TABLE system.validation_errors (
    error_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    batch_id BIGINT NOT NULL,
    source_row_number INTEGER NOT NULL,
    rule_code VARCHAR(20) NOT NULL,
    column_name VARCHAR(100),
    original_value TEXT,
    description TEXT NOT NULL,
    severity VARCHAR(10) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'open',
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    resolved_at TIMESTAMPTZ,
    resolved_by BIGINT,

    CONSTRAINT fk_errors_batch
        FOREIGN KEY (batch_id)
        REFERENCES system.import_batches (batch_id),

    CONSTRAINT fk_errors_user
        FOREIGN KEY (resolved_by)
        REFERENCES system.users (user_id),

    CONSTRAINT chk_errors_row
        CHECK (source_row_number > 0),

    CONSTRAINT chk_errors_severity
        CHECK (severity IN ('WARNING', 'ERROR')),

    CONSTRAINT chk_errors_status
        CHECK (status IN ('open', 'resolved', 'accepted')),

    CONSTRAINT chk_errors_resolution
        CHECK (
            (
                status = 'open'
                AND resolved_at IS NULL
                AND resolved_by IS NULL
            )
            OR
            (
                status IN ('resolved', 'accepted')
                AND resolved_at IS NOT NULL
                AND resolved_by IS NOT NULL
            )
        ),

    CONSTRAINT chk_errors_acceptance
        CHECK (
            status <> 'accepted'
            OR severity = 'WARNING'
        )
);


CREATE TABLE system.audit_log (
    log_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id BIGINT NOT NULL,
    batch_id BIGINT,
    action VARCHAR(100) NOT NULL,
    entity_type VARCHAR(100),
    entity_id TEXT,
    old_values JSONB,
    new_values JSONB,
    result VARCHAR(20) NOT NULL,
    description TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_audit_user
        FOREIGN KEY (user_id)
        REFERENCES system.users (user_id),

    CONSTRAINT fk_audit_batch
        FOREIGN KEY (batch_id)
        REFERENCES system.import_batches (batch_id),

    CONSTRAINT chk_audit_result
        CHECK (result IN ('success', 'failure'))
);

COMMIT;