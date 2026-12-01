const std = @import("std");
const util = @import("util.zig");
const Box = @import("box.zig").Box;
const other = @import("extra/other.zig");

pub fn main() void {
    var b: Box = .{ .n = 0 };
    b.grow();
    util.helper(&b);
    other.helper();
    const f: *const fn (*Box) void = &util.helper;
    f(&b);
    // util.helper(&b) in a comment is not a call
    const s = "util.helper(&b)";
    _ = s;
    var c = Box.init();
    c.grow();
    run(&b);
}

fn run(b: anytype) void {
    b.grow();
}

test "main grows the box" {
    var b: Box = .{ .n = 0 };
    util.helper(&b);
    try std.testing.expect(b.n == 1);
}

test {
    _ = @import("extra/pool.zig");
}
