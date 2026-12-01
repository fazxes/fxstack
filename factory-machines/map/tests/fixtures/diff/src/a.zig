const std = @import("std");

/// Adds two numbers.
pub fn add(a: i32, b: i32) i32 {
    return a + b;
}

pub fn gone() void {}

const Box = struct {
    n: i32,

    pub fn grow(self: *Box) void {
        self.n += 1;
    }
};

test "adds" {
    const Fake = struct {
        fn observe() i32 {
            return 1;
        }
    };
    try std.testing.expect(add(1, Fake.observe()) == 2);
}
