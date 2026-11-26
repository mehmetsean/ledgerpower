namespace LedgerPower.Fx.Tests;

public static class Repo
{
    public static string Root { get; } = Find(AppContext.BaseDirectory);

    public static string Formulas => Path.Combine(Root, "formulas");

    private static string Find(string start)
    {
        for (var folder = new DirectoryInfo(start); folder is not null; folder = folder.Parent)
        {
            if (File.Exists(Path.Combine(folder.FullName, "global.json")))
            {
                return folder.FullName;
            }
        }

        throw new InvalidOperationException("no global.json above the test folder");
    }
}
