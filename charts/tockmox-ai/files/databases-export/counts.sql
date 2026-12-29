-- SPDX-License-Identifier: Apache-2.0
-- The rows of every table a dump holds, as one JSON object. The export runs this in the
-- snapshot the dump is taken from, and install/restore-databases.py runs it on the restored
-- copy: the two answers must be equal.
SELECT coalesce(json_object_agg(name, rows ORDER BY name), '{}'::json) FROM (
  SELECT format('%I.%I', n.nspname, c.relname) AS name,
         (xpath('/row/n/text()', query_to_xml(format('SELECT count(*) AS n FROM ONLY %I.%I', n.nspname, c.relname), false, true, '')))[1]::text::bigint AS rows
  FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
  WHERE c.relkind = 'r' AND c.relpersistence <> 't' AND n.nspname <> 'information_schema' AND n.nspname !~ '^pg_'
) t;
