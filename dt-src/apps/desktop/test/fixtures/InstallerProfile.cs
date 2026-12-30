// Linked only into the smoke-test binaries. Both installer namespaces resolve
// these names before the System and Microsoft.Win32 imports. No HKCU fallback.
using Microsoft.Win32;
using Microsoft.Win32.SafeHandles;
using System;
using System.ComponentModel;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Security.AccessControl;

namespace Lucern
{
    internal static class Environment
    {
        public enum SpecialFolder { DesktopDirectory, Programs, LocalApplicationData }

        public static string Root
        {
            get
            {
                var dir = System.Environment.GetEnvironmentVariable("LUCERN_INSTALLER_TEST_PROFILE");
                if (String.IsNullOrEmpty(dir) || !Directory.Exists(dir))
                    throw new InvalidOperationException("Missing disposable installer profile");
                return dir;
            }
        }

        public static string CommandLine { get { return System.Environment.CommandLine; } }

        public static string GetEnvironmentVariable(string name)
        {
            if (name == "LOCALAPPDATA") return GetFolderPath(SpecialFolder.LocalApplicationData);
            if (name == "OPEN_DEEPTUTOR_TEST_HOME") return Root;
            return System.Environment.GetEnvironmentVariable(name);
        }

        public static string GetFolderPath(SpecialFolder folder)
        {
            return Directory.CreateDirectory(Path.Combine(Root, folder.ToString())).FullName;
        }
    }

    internal static class Registry
    {
        [DllImport("advapi32.dll", CharSet = CharSet.Unicode)]
        private static extern int RegLoadAppKey(string file, out SafeRegistryHandle handle,
            int access, int options, int reserved);

        public static readonly RegistryKey CurrentUser = OpenProfile();

        private static RegistryKey OpenProfile()
        {
            SafeRegistryHandle handle;
            int result = RegLoadAppKey(Path.Combine(Environment.Root, "test.hiv"),
                out handle, (int)(RegistryRights.ReadKey | RegistryRights.WriteKey), 0, 0);
            if (result != 0) throw new Win32Exception(result);
            return RegistryKey.FromHandle(handle);
        }

#if PROFILE_PROBE
        public static void Main(string[] args)
        {
            Console.OutputEncoding = new UTF8Encoding(false);
            using (var root = CurrentUser)
            {
                if (args.Length == 0)
                {
                    using (var pdf = root.CreateSubKey(@"Software\Classes\.pdf"))
                        pdf.SetValue("", "Fixture.Reader");
                    return;
                }
                using (var key = root.OpenSubKey(args[0]))
                {
                    var value = key == null ? null : key.GetValue(args[1]);
                    if (value != null) Console.Write("value:" + value);
                }
            }
        }
#endif
    }
}
