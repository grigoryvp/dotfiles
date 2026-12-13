-- Tests of helpers, run by hammerspoon/test.lua after its own.

local parts = split("  Иван  Петров\tx ")
assert(#parts == 3)
assert(parts[1] == "Иван" and parts[2] == "Петров" and parts[3] == "x")
assert(#split("") == 0)
parts = split("a,b,,c", "[^,]+")
assert(#parts == 3)
assert(parts[1] == "a" and parts[2] == "b" and parts[3] == "c")


assert(count({}) == 0)
assert(count({1, 2, a = 3}) == 3)
