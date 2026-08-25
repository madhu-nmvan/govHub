-- Workspace assignment is derived from role at runtime. The dedicated
-- govhub_users table intentionally contains only name, username, password,
-- and role.

-- UI choices and proposal terminology are data, so the React workspace does
-- not carry business configuration or lists in its bundle.
INSERT INTO govhub_items (pk, sk, entity_type, payload)
VALUES (
    'CONFIG#TASKFORCE',
    'UI',
    'TASKFORCE_UI_CONFIG',
    jsonb_build_object(
        'PK', 'CONFIG#TASKFORCE',
        'SK', 'UI',
        'entity_type', 'TASKFORCE_UI_CONFIG',
        'hold_reasons', jsonb_build_array(
            'Funding not approved',
            'Scope not locked down',
            'Significant scope change',
            'Project descoped'
        ),
        'cancellation_reasons', jsonb_build_array(
            'Access Request Only', 'Cannot Determine', 'Deprioritized', 'Duplicate',
            'EA Support Only', 'Inactivity', 'Incorrect Submission',
            'No Solution Required', 'Not Architecturally Significant',
            'Replaced by Another Request', 'Resubmit as AI Request',
            'Resubmit as Non-AI Request', 'Test Ticket', 'Other'
        ),
        'meeting_types', jsonb_build_array(
            'Governance Task Force Deep Dive',
            'Solution Review',
            'Portfolio Coordination'
        ),
        'complexity_slas', jsonb_build_object('LOW', 30, 'MEDIUM', 60, 'HIGH', 90),
        'terminology', jsonb_build_object(
            'request_clock', 'Request-level clock',
            'team_clock', 'Team clock',
            'submitter_time', 'Time with submitter',
            'governance_time', 'Time with governance team',
            'taskforce_time', 'Time with Task Force Lead',
            'waiting_reviewer', 'Waiting on the submitter',
            'waiting_submitter', 'Action needed from you',
            'held', 'On hold with the Task Force Lead'
        )
    )
)
ON CONFLICT (pk, sk) DO UPDATE
SET entity_type = EXCLUDED.entity_type,
    payload = EXCLUDED.payload,
    updated_at = now();

-- The source request contains canonical answers. These rows materialize which
-- of those answers each governance team received in its complete package.
WITH answer_map(team_id, question_code) AS (
    VALUES
        ('TEAM-RAI', 'GI.4'), ('TEAM-RAI', 'GI.5'), ('TEAM-RAI', 'GI.6'),
        ('TEAM-RAI', 'GI.7'), ('TEAM-RAI', 'GI.8'), ('TEAM-RAI', 'GI.12'),
        ('TEAM-COMP', 'GI.3'), ('TEAM-COMP', 'GI.4'), ('TEAM-COMP', 'GI.5'),
        ('TEAM-COMP', 'GI.8'), ('TEAM-COMP', 'GI.12'),
        ('TEAM-PRIV', 'GI.5'), ('TEAM-PRIV', 'GI.8'), ('TEAM-PRIV', 'GI.9'),
        ('TEAM-PRIV', 'GI.12'),
        ('TEAM-INFO', 'GI.8'), ('TEAM-INFO', 'GI.9'), ('TEAM-INFO', 'GI.10'),
        ('TEAM-INFO', 'GI.12'),
        ('TEAM-EA', 'GI.4'), ('TEAM-EA', 'GI.9'), ('TEAM-EA', 'GI.12'),
        ('TEAM-ESG', 'GI.4'), ('TEAM-ESG', 'GI.8'), ('TEAM-ESG', 'GI.9'),
        ('TEAM-ESG', 'GI.12'),
        ('TEAM-CAT', 'GI.3'), ('TEAM-CAT', 'GI.4'), ('TEAM-CAT', 'GI.5'),
        ('TEAM-CAT', 'GI.12'),
        ('TEAM-VSRM', 'GI.9'), ('TEAM-VSRM', 'GI.10'), ('TEAM-VSRM', 'GI.12'),
        ('TEAM-OAGC', 'GI.9'), ('TEAM-OAGC', 'GI.10'), ('TEAM-OAGC', 'GI.12')
), mapped AS (
    SELECT
        package.pk,
        package.payload ->> 'team_id' AS team_id,
        package.payload ->> 'team_name' AS team_name,
        answer.payload AS answer
    FROM govhub_items AS package
    JOIN answer_map
      ON answer_map.team_id = package.payload ->> 'team_id'
    JOIN govhub_items AS answer
      ON answer.pk = package.pk
     AND answer.entity_type = 'ANSWER'
     AND answer.payload ->> 'question_code' = answer_map.question_code
    WHERE package.entity_type = 'TEAM_PACKAGE'
)
INSERT INTO govhub_items (pk, sk, entity_type, payload)
SELECT
    pk,
    'TEAM_ANSWER#' || team_id || '#' || (answer ->> 'question_code'),
    'TEAM_ANSWER',
    jsonb_build_object(
        'PK', pk,
        'SK', 'TEAM_ANSWER#' || team_id || '#' || (answer ->> 'question_code'),
        'entity_type', 'TEAM_ANSWER',
        'request_id', answer ->> 'request_id',
        'team_id', team_id,
        'team_name', team_name,
        'question_code', answer ->> 'question_code',
        'question_text', answer ->> 'question_text',
        'value', answer ->> 'value',
        'source', answer ->> 'source',
        'relevance_score', (answer ->> 'relevance_score')::int,
        'confirmed_by', answer ->> 'confirmed_by',
        'confirmed_at', answer ->> 'confirmed_at'
    )
FROM mapped
ON CONFLICT (pk, sk) DO NOTHING;

-- Every seeded request also has database-resident context answers for each
-- activated team, including portfolio records that predate the canonical form.
WITH packages AS (
    SELECT
        package.pk,
        package.payload ->> 'request_id' AS request_id,
        package.payload ->> 'team_id' AS team_id,
        package.payload ->> 'team_name' AS team_name,
        request.payload AS request
    FROM govhub_items AS package
    JOIN govhub_items AS request
      ON request.pk = package.pk
     AND request.sk = 'META'
    WHERE package.entity_type = 'TEAM_PACKAGE'
), generated AS (
    SELECT packages.*, context.*
    FROM packages
    CROSS JOIN LATERAL (
        VALUES
            ('CTX.1', 'What type of governance request is this?', packages.request ->> 'request_type'),
            ('CTX.2', 'Which business unit owns this request?', packages.request ->> 'business_unit'),
            ('CTX.3', 'What risk and complexity were recorded?',
                concat(packages.request ->> 'risk_tier', ' risk · ', packages.request ->> 'complexity_tier', ' complexity'))
    ) AS context(question_code, question_text, answer_value)
)
INSERT INTO govhub_items (pk, sk, entity_type, payload)
SELECT
    pk,
    'TEAM_ANSWER#' || team_id || '#' || question_code,
    'TEAM_ANSWER',
    jsonb_build_object(
        'PK', pk,
        'SK', 'TEAM_ANSWER#' || team_id || '#' || question_code,
        'entity_type', 'TEAM_ANSWER',
        'request_id', request_id,
        'team_id', team_id,
        'team_name', team_name,
        'question_code', question_code,
        'question_text', question_text,
        'value', answer_value,
        'source', 'request record',
        'relevance_score', 100
    )
FROM generated
ON CONFLICT (pk, sk) DO NOTHING;
