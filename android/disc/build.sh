# Sourced by the Android builds: compiles libchdr ($chdr) for $target into $work/chdr.o.
# The interface is ours alone, so the names stay inside the driver.
"$target-linux-android28-clang" -O2 -DNDEBUG -fPIC -fvisibility=hidden -w -I"$chdr/include" -c "$chdr/unity.c" -o "$work/chdr.o"
