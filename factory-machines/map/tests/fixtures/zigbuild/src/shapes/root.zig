const build_options = @import("build_options");

pub fn area(side: u32) u32 {
    return if (build_options.fast) side else side * side;
}

test "area" {
    try @import("std").testing.expect(area(2) == 4);
}
