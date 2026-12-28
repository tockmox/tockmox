<?php
// SPDX-License-Identifier: Apache-2.0
//   db.php copy FROM TO   SQLite's own online backup, safe while Grocy writes, then a check of the copy
//   db.php check FILE     PRAGMA integrity_check, and Grocy's own tables are there
//   db.php count FILE     how many products and tasks it holds
// Exit 0 good, 1 not.
function open_db(string $file, int $flags): SQLite3
{
    $db = new SQLite3($file, $flags);
    $db->enableExceptions(true);
    $db->busyTimeout(60000);
    return $db;
}
function check(string $file): void
{
    $db = open_db($file, SQLITE3_OPEN_READONLY);
    $said = $db->querySingle('PRAGMA integrity_check');
    if ($said !== 'ok') {
        throw new Exception('the integrity check says: ' . $said);
    }
    if ((int) $db->querySingle("SELECT count(*) FROM sqlite_master WHERE type = 'table' AND name IN ('users', 'products', 'migrations')") !== 3) {
        throw new Exception('it is not a Grocy database');
    }
    $db->close();
}
try {
    [, $verb, $file] = $argv;
    if ($verb === 'copy') {
        $from = open_db($file, SQLITE3_OPEN_READONLY);
        $to = open_db($argv[3], SQLITE3_OPEN_READWRITE | SQLITE3_OPEN_CREATE);
        if (!$from->backup($to)) {
            throw new Exception('the copy did not finish');
        }
        $to->close();
        $from->close();
        check($argv[3]);
    } elseif ($verb === 'check') {
        check($file);
    } elseif ($verb === 'count') {
        $db = open_db($file, SQLITE3_OPEN_READONLY);
        echo $db->querySingle('SELECT count(*) FROM products'), ' products, ', $db->querySingle('SELECT count(*) FROM tasks'), " tasks\n";
    } else {
        throw new Exception('copy, check or count');
    }
} catch (Throwable $why) {
    fwrite(STDOUT, 'STOP: the database: ' . $why->getMessage() . "\n");
    exit(1);
}
