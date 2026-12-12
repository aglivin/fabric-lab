# infra/release

Deployment pipeline `dp-fabriclab`, folders, tags, a shortcut, and the Git binding of the `dev` workspace. Apply order and sign-in: [`infra/README.md`](../README.md).

## `dp-fabriclab` is a comparison tool

The Development, Test and Production stages are bound to `ws-fabriclab-dev`, `ws-fabriclab-test` and `ws-fabriclab-prod`. Use the pipeline only to compare stages in the Fabric UI.

Never use **Deploy** to Test or Production:

- It copies the item definitions of the source workspace. It does not read `deploy/parameter.yml`, so ids of `dev` can reach `prod`.
- It does not run `ops/seed_env.py`, so the Warehouse SQL, the access rules and the data do not match the items.
- It skips the review, the integration tests and the approval on the `prod` environment.

`deploy/deploy.py` is the only path to test and prod, see [`docs/cicd.md`](../../docs/cicd.md#1-three-deployment-mechanisms).

If somebody clicked **Deploy**: run the `deploy` workflow on `main`. It publishes the definitions from git again for every type in `ITEM_TYPES`, then runs the seed. Items of the types in `MANUAL_ITEM_TYPES` (`deploy/deploy.py`) stay; delete them by hand.
