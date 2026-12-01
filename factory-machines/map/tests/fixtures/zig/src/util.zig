const Box = @import("box.zig").Box;

pub fn helper(b: *Box) void {
    b.grow();
}

pub const Ops = struct {
    run: *const fn (*Box) void = helper,
};

pub fn twice(b: *Box) void {
    b.grow();
    b.grow();
}

pub fn onlyStored(b: *Box) void {
    _ = b;
}

pub const table = [_]*const fn (*Box) void{onlyStored};

pub fn neverCalled(b: *Box) void {
    _ = b;
}
