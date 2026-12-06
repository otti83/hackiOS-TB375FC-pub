#!/bin/sh
# Host test of the charger write stage (fake chip). Needs clang++; the kernel headers are the stubs in ./stub. Unresolved kernel symbols
# are fine: the test never calls them.
cd "$(dirname "$0")" && clang++ -std=c++17 -Wall -Wextra -Wno-unused-parameter -Wno-unused-function -Istub -static -o /tmp/charger_sim charger_sim.cpp -Wl,--unresolved-symbols=ignore-all && /tmp/charger_sim
