using System;
using System.Runtime.InteropServices;
using System.Windows.Forms;

namespace Teamora
{
    static class Program
    {
        [DllImport("user32.dll")] static extern bool SetProcessDPIAware();

        [STAThread]
        static void Main()
        {
            try { SetProcessDPIAware(); } catch { }
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            while (true)
            {
                UserRecord user;
                using (var login = new LoginForm())
                {
                    if (login.ShowDialog() != DialogResult.OK) return;
                    user = login.User;
                }
                var main = new MainForm(user);
                Application.Run(main);
                if (!main.LoggedOut) return;
            }
        }
    }
}
