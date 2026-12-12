#!/usr/bin/env bash
set -euo pipefail

remote=$1
source=$2
branch=${3:-fabric-git-sync}
syncable='\.(Notebook|VariableLibrary|Dataflow)$|/pl_api_weather\.DataPipeline$'

index_dir=$(mktemp -d)
trap 'rm -rf "$index_dir"' EXIT
export GIT_INDEX_FILE=$index_dir/index

items=()
while IFS= read -r item; do
  items+=("$item")
done < <(git ls-tree --name-only "$source" workspace/ | grep -E "$syncable")
git ls-tree -r --full-tree "$source" -- "${items[@]}" | git update-index --add --index-info
tree=$(git write-tree)

parent=$(git ls-remote "$remote" "refs/heads/$branch" | cut -f1)
parent_args=()
if [ -n "$parent" ]; then
  git fetch -q "$remote" "refs/heads/$branch"
  if [ "$(git rev-parse "$parent^{tree}")" = "$tree" ]; then
    echo "$branch is up to date"
    exit 0
  fi
  parent_args=(-p "$parent")
fi
commit=$(git commit-tree "$tree" ${parent_args[@]+"${parent_args[@]}"} -m "chore: sync $source")
git push "$remote" "$commit:refs/heads/$branch"
