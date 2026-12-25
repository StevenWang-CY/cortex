-- What was agreed to, done, answered and taken back stands in the record of each suggestion.
-- These repeated it, one row for every part.
DROP TABLE intervention_consent_evidence;
DROP TABLE intervention_receipts;
DROP TABLE intervention_transitions;
DROP TABLE intervention_dispatch_bindings;
DROP TABLE intervention_restores;
DROP TABLE intervention_authorizations;

-- What versions up to 0.6 had learned of somebody, and nobody reads any more.
DELETE FROM key_values WHERE namespace = 'cortex' AND key <> 'consent_ladder_state'
    AND key <> 'suggestions_by_rule' AND key NOT GLOB 'day:*';
