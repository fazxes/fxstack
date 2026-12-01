const std = @import("std");
const Box = @import("../box.zig").Box;

pub const Pool = struct {
    count: u32 = 0,

    pub fn init() !Pool {
        return .{};
    }

    pub fn add(self: *Pool) void {
        self.count += 1;
    }
};

pub fn fill() !void {
    var p = try Pool.init();
    p.add();
    var q = Pool{};
    q.add();
    if (!isEmpty(&q)) q.add();
}

fn isEmpty(p: *Pool) bool {
    return p.count == 0;
}

pub fn Wrapper(comptime T: type) type {
    return struct {
        inner: T,

        pub fn poke(self: *@This()) void {
            _ = self;
            helperInGeneric();
        }
    };
}

fn helperInGeneric() void {}

test "pool fills" {
    const Local = struct {
        pool: Pool = .{},

        fn go(self: *@This()) void {
            self.pool.add();
        }
    };
    var l: Local = .{};
    l.go();
    try fill();
    var boxes = [_]Box{.{ .n = 0 }};
    for (&boxes) |*b| b.grow();
    var w: Wrapper(u8) = .{ .inner = 1 };
    w.poke();
    try std.testing.expect(boxes[0].n == 1);
    {
        var x: Pool = .{};
        x.add();
    }
    {
        var x: Box = .{ .n = 0 };
        x.grow();
    }
}
