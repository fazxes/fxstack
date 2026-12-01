const std = @import("std");

pub fn build(b: *std.Build) void {
    const target = b.standardTargetOptions(.{});
    const optimize = b.standardOptimizeOption(.{});

    const options = b.addOptions();
    options.addOption(bool, "fast", false);

    const shapes = b.createModule(.{
        .root_source_file = b.path("src/shapes/root.zig"),
        .target = target,
        .optimize = optimize,
    });
    shapes.addImport("build_options", options.createModule());

    const exe = b.addExecutable(.{
        .name = "app",
        .root_module = b.createModule(.{
            .root_source_file = b.path("src/main.zig"),
            .target = target,
            .optimize = optimize,
        }),
    });
    exe.root_module.addImport("shapes", shapes);
    b.installArtifact(exe);

    const run_cmd = b.addRunArtifact(exe);
    run_cmd.step.dependOn(b.getInstallStep());
    const run_step = b.step("run", "Run the app");
    run_step.dependOn(&run_cmd.step);

    const shape_tests = b.addTest(.{ .root_module = shapes });
    const test_step = b.step("test", "Run the shape tests");
    test_step.dependOn(&b.addRunArtifact(shape_tests).step);

    const tool = b.addExecutable(.{
        .name = "tool",
        .root_module = b.createModule(.{
            .root_source_file = b.path("src/tool.zig"),
            .target = target,
            .optimize = optimize,
        }),
    });
    tool.root_module.addImport("geometry", shapes);
    const tool_step = b.step("tool", "Build the tool");
    tool_step.dependOn(&b.addInstallArtifact(tool, .{}).step);

    const plain = b.addExecutable(.{
        .name = "plain",
        .root_module = b.createModule(.{
            .root_source_file = b.path("src/plain.zig"),
            .target = target,
            .optimize = optimize,
        }),
    });
    const plain_step = b.step("plain", "Build the plain program");
    plain_step.dependOn(&b.addInstallArtifact(plain, .{}).step);
}
