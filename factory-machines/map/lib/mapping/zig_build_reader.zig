//! map's reader for a Zig build: the steps, what each depends on, every compilation's root module, and every
//! module's root file and import names, from the build system's own configuration (std.Build.Configuration,
//! Zig 0.17). map compiles this file with the checkout's own `zig` and runs it on the file that
//! `zig build --print-configuration-path` names. One tab-separated line per fact, on stderr:
//!
//!   step <i> <tag> <name> [<description, for a top-level step>]
//!   dep <step> <a step it depends on>
//!   compile <step> <kind: exe, lib, obj, test, test_obj> <root module> <root name>
//!   module <i> <package: "root" or a dependency's prefix> <root file: build-root relative, "-" for none,
//!          "generated", or "<base>:<path>">
//!   import <module> <name> <module>          one line per entry in the module's import table
const std = @import("std");
const Configuration = std.Build.Configuration;

pub fn main(init: std.process.Init) !void {
    const arena = init.arena.allocator();
    const io = init.io;
    const args = try init.minimal.args.toSlice(arena);
    if (args.len != 2) return error.Usage;
    const file = try std.Io.Dir.cwd().openFile(io, args[1], .{});
    defer file.close(io);
    const conf = try Configuration.loadFile(arena, io, file);
    var seen: std.array_hash_map.Auto(u32, void) = .empty;
    var queue: std.ArrayList(Configuration.Module.Index) = .empty;
    for (conf.steps, 0..) |step, si| {
        const tag = step.extended.tag(&conf);
        if (tag == .top_level) {
            const top = step.extended.get(conf.extra).top_level;
            std.debug.print("step\t{d}\t{s}\t{s}\t{s}\n", .{ si, @tagName(tag), step.name.slice(&conf), top.description.slice(&conf) });
        } else {
            std.debug.print("step\t{d}\t{s}\t{s}\n", .{ si, @tagName(tag), step.name.slice(&conf) });
        }
        for (step.deps.slice(&conf)) |dep| std.debug.print("dep\t{d}\t{d}\n", .{ si, @backingInt(dep) });
        if (tag != .compile) continue;
        const compile = step.extended.get(conf.extra).compile;
        std.debug.print("compile\t{d}\t{s}\t{d}\t{s}\n", .{ si, @tagName(compile.flags3.kind), @backingInt(compile.root_module), compile.root_name.slice(&conf) });
        try queue.append(arena, compile.root_module);
    }
    while (queue.pop()) |mod_index| {
        const gop = try seen.getOrPut(arena, @backingInt(mod_index));
        if (gop.found_existing) continue;
        const mod = mod_index.get(&conf);
        const id = @backingInt(mod_index);
        if (mod.root_source_file.unwrap()) |lp| {
            switch (lp.get(&conf)) {
                .source_path => |sp| {
                    const package = if (sp.owner == .root) "root" else sp.owner.depPrefixSlice(&conf);
                    std.debug.print("module\t{d}\t{s}\t{s}\n", .{ id, package, sp.sub_path.slice(&conf) });
                },
                .generated => std.debug.print("module\t{d}\troot\tgenerated\n", .{id}),
                .relative => |r| std.debug.print("module\t{d}\troot\t{s}:{s}\n", .{ id, @tagName(r.flags.base), r.sub_path.slice(&conf) }),
            }
        } else std.debug.print("module\t{d}\troot\t-\n", .{id});
        if (@backingInt(mod.import_table) == std.math.maxInt(u32)) continue;
        const table = mod.import_table.get(&conf).imports.mal;
        for (table.items(.name), table.items(.module)) |name, other| {
            std.debug.print("import\t{d}\t{s}\t{d}\n", .{ id, name.slice(&conf), @backingInt(other) });
            try queue.append(arena, other);
        }
    }
}
