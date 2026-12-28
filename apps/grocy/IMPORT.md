<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# Bring your data from another Grocy

You already run Grocy somewhere, and want its data here. You copy its data folder. **Your old Grocy is not changed.**

**Not tested yet.** Do it before you put anything into the new Grocy: this replaces everything in it.

1. **Update the old Grocy** to the version here, 4.8.1, or an older one. Data from a newer version does not work here.
2. **Stop the old Grocy,** so that nothing changes while you copy. Copy its `data` folder to your computer. It holds
   `grocy.db` and a folder `storage`.
3. Send both to the new Grocy, from inside that folder:

   ```bash
   : "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you start in README.md}"
   test -f grocy.db && tar cf - grocy.db storage \
     | kubectl --context "$KUBE_CONTEXT" -n grocy exec -i deployment/grocy -c grocy -- tar xof - -C /data
   kubectl --context "$KUBE_CONTEXT" -n grocy rollout restart deployment/grocy
   ```

   The restart brings the database up to this version.
4. **Check:** open Grocy, compare the number of products with the old one, and look at one that has a picture.
5. Make a backup now ([step 6](README.md#6-check-the-first-backup)). Keep the old Grocy until you have
   [tried a restore](README.md#try-a-restore).

**The people come along, but nobody signs in with a Grocy password here.** Somebody gets their old account when their
user name in Grocy is the same as in the identity provider. Otherwise, their first visit makes a new one.

From a list or a spreadsheet: Grocy has no import page for that. Its project has an API, which this setup keeps behind
the sign-in.
