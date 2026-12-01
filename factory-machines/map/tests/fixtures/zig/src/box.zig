pub const Box = struct {
    n: u32,

    const Self = @This();

    pub fn grow(self: *Self) void {
        self.n += 1;
        self.bump();
    }

    fn bump(self: *Self) void {
        _ = self;
    }

    pub fn init() Box {
        return .{ .n = 0 };
    }
};

pub const Other = struct {
    pub fn grow(self: *Other) void {
        _ = self;
    }
};
