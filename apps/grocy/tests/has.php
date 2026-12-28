<?php
// SPDX-License-Identifier: Apache-2.0
// Ends well when the data folder in DATA holds the task named MARKER and the upload with it.
$m = getenv('MARKER');
$d = getenv('DATA');
$db = new SQLite3("$d/grocy.db", SQLITE3_OPEN_READONLY);
$ask = $db->prepare('SELECT count(*) FROM tasks WHERE name = :m');
$ask->bindValue(':m', $m);
$tasks = $ask->execute()->fetchArray()[0];
$file = "$d/storage/userfiles/$m.txt";
exit($tasks === 1 && is_file($file) && file_get_contents($file) === $m ? 0 : 1);
