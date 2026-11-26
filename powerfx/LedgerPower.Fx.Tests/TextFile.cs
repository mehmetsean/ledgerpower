using System.Text;

namespace LedgerPower.Fx.Tests;

public static class TextFile
{
    public const int MaxBytes = 20_000;

    public static string Read(string path)
    {
        var name = Path.GetFileName(path);
        try
        {
            var info = new FileInfo(path);
            if (info.LinkTarget is not null)
            {
                throw new LoadException($"{name}: the file is a link");
            }

            if (info.Length == 0)
            {
                throw new LoadException($"{name}: the file is empty or not a regular file");
            }

            using var stream = info.OpenRead();
            var buffer = new byte[MaxBytes + 1];
            var length = stream.ReadAtLeast(buffer, buffer.Length, throwOnEndOfStream: false);
            if (length > MaxBytes)
            {
                throw new LoadException($"{name}: the file is larger than {MaxBytes} bytes");
            }

            var strict = new UTF8Encoding(false, throwOnInvalidBytes: true);
            var text = strict.GetString(buffer, 0, length);
            return text.StartsWith('\uFEFF') ? text[1..] : text;
        }
        catch (DecoderFallbackException)
        {
            throw new LoadException($"{name}: the file is not UTF-8 text");
        }
        catch (Exception error) when (error
            is IOException or UnauthorizedAccessException or ArgumentException)
        {
            throw new LoadException($"{name}: cannot read the file");
        }
    }
}
