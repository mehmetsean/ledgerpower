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

            using var stream = info.OpenRead();
            var buffer = new byte[MaxBytes + 1];
            var length = stream.ReadAtLeast(buffer, buffer.Length, throwOnEndOfStream: false);
            if (length > MaxBytes)
            {
                throw new LoadException($"{name}: the file is larger than {MaxBytes} bytes");
            }

            var strict = new UTF8Encoding(false, throwOnInvalidBytes: true);
            return strict.GetString(buffer, 0, length);
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException)
        {
            throw new LoadException($"{name}: cannot read the file");
        }
        catch (DecoderFallbackException)
        {
            throw new LoadException($"{name}: the file is not UTF-8 text");
        }
    }
}
