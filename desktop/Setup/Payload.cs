using System;
using System.Collections.Generic;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Security.Cryptography;
using System.Text;

namespace AgentDemo.Setup
{
    internal static class Payload
    {
        // A corrupt or truncated download must fail before touching the current app.
        private const string Trailer = "AgentDemoZIP-1.0";
        private const int TrailerBytes = 32 + 8 + 16;
        internal static string CheckedPath(string root, string name)
        {
            if (string.IsNullOrWhiteSpace(name) || name.IndexOfAny(new[] { '\\', ':', '\0' }) >= 0
                || name.Split('/').Any(x => x == "" || x == "." || x == ".." || x.EndsWith(" ") || x.EndsWith(".")))
                throw new InvalidDataException();
            var path = Path.GetFullPath(Path.Combine(root, name));
            if (!path.StartsWith(Path.GetFullPath(root) + "\\", StringComparison.OrdinalIgnoreCase))
                throw new InvalidDataException();
            return path;
        }

        internal static List<string> Extract(string source, string stage, Action<int> report)
        {
            byte[] bytes;
            byte[] expected;
            long stubLength;
            using (var stream = File.OpenRead(source))
            using (var reader = new BinaryReader(stream))
            {
                if (stream.Length <= TrailerBytes) throw new InvalidDataException();
                stream.Position = stream.Length - TrailerBytes;
                expected = reader.ReadBytes(32);
                var length = reader.ReadInt64();
                stubLength = stream.Length - TrailerBytes - length;
                if (Encoding.ASCII.GetString(reader.ReadBytes(16)) != Trailer || length < 1
                    || length > 512 * 1024 * 1024 || stubLength < 1024 || stubLength > 4 * 1024 * 1024)
                    throw new InvalidDataException();
                stream.Position = stubLength;
                bytes = reader.ReadBytes((int)length);
                using (var hash = SHA256.Create())
                    if (!hash.ComputeHash(bytes).SequenceEqual(expected)) throw new InvalidDataException();
                stream.Position = 0;
                File.WriteAllBytes(Path.Combine(stage, "Uninstall.exe"), reader.ReadBytes((int)stubLength));
            }
            report(8);
            var names = new HashSet<string>(StringComparer.OrdinalIgnoreCase) {
                "desktop.json", "installation.json", "Uninstall.exe"
            };
            using (var stream = new MemoryStream(bytes, false))
            using (var archive = new ZipArchive(stream, ZipArchiveMode.Read))
            {
                long total = 0;
                int previous = 8;
                foreach (var entry in archive.Entries)
                {
                    total += entry.Length;
                    if (total > 1536L * 1024 * 1024 || !names.Add(entry.FullName))
                        throw new InvalidDataException();
                    var target = CheckedPath(stage, entry.FullName);
                    Directory.CreateDirectory(Path.GetDirectoryName(target));
                    using (var input = entry.Open())
                    using (var file = new FileStream(target, FileMode.CreateNew, FileAccess.Write, FileShare.None))
                    {
                        input.CopyTo(file);
                        if (file.Length != entry.Length) throw new InvalidDataException();
                    }
                    int step = 8 + names.Count * 82 / archive.Entries.Count;
                    if (step > previous) { report(step); previous = step; }
                }
            }
            foreach (var path in new[] {
                "AgentDemo.exe", "WebView2Loader.dll", "workspace/runtime/python/python.exe",
                "workspace/runtime/postgres/bin/pg_ctl.exe", "workspace/runtime/postgres/lib/vector.dll",
                "workspace/backend/app/desktop_runtime.py", "workspace/frontend/dist/index.html"
            })
                if (!names.Contains(path)) throw new InvalidDataException();
            return names.OrderBy(x => x, StringComparer.OrdinalIgnoreCase).ToList();
        }

        internal static IEnumerable<string> RegularFiles(string root)
        {
            // Uninstall never follows symlinks or directory junctions.
            if ((File.GetAttributes(root) & FileAttributes.ReparsePoint) != 0)
                throw new InvalidDataException();
            foreach (var item in Directory.EnumerateFileSystemEntries(root))
            {
                var attributes = File.GetAttributes(item);
                if ((attributes & FileAttributes.ReparsePoint) != 0)
                    throw new InvalidDataException();
                if ((attributes & FileAttributes.Directory) == 0) yield return item;
                else foreach (var file in RegularFiles(item)) yield return file;
            }
        }

        internal static void RemoveTree(string root, HashSet<string> allowed)
        {
            if (!Directory.Exists(root)) return;
            var files = RegularFiles(root).ToList();
            if (allowed != null && files.Any(item => !allowed.Contains(
                item.Substring(root.Length + 1).Replace('\\', '/'))))
                throw new SetupFailure("EXTRA");
            // A second check for unexpected entries at removal time avoids deleting new files.
            foreach (var file in files) File.Delete(file);
            RemoveEmpty(root);
        }

        private static void RemoveEmpty(string folder)
        {
            foreach (var item in Directory.GetDirectories(folder))
            {
                if ((File.GetAttributes(item) & FileAttributes.ReparsePoint) != 0)
                    throw new InvalidDataException();
                RemoveEmpty(item);
            }
            Directory.Delete(folder);
        }
    }
}
