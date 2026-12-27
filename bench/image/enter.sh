#!/bin/sh
# Starts what is measured, in the container, as soon as somebody writes to /state/go. The container is
# there by then, so its own start is not in any time.
#
#   enter.sh CPUS USER PATH_OF_GIT PROGRAM [ARGUMENT...]
set -eu
cpus=$1 user=$2 git=$3
shift 3
export HOME=/home/git USER="$user" PATH="$git:/usr/local/bin:/usr/bin:/bin"
# From here on everything runs on the processors of the server.
taskset -cp "$cpus" $$ > /dev/null
[ "$user" = git ] || export HOME=/state/data
# The program is in memory before the clock starts, and counts as page cache of this container.
cat "$(command -v "$1")" "$(command -v git)" > /dev/null
if [ -e /state/ssh/sshd_config ]; then /usr/sbin/sshd -f /state/ssh/sshd_config -E /state/ssh/log; fi
echo ready > /state/ready
read -r _ < /state/go
exec setpriv --reuid "$user" --regid "$user" --clear-groups ${CYCLES:+cycles /state/data/cycles} "$@" >> /state/log 2>&1
