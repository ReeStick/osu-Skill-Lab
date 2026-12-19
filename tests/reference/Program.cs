using System.Security.Cryptography;
using System.Text.Json;
using osu.Framework.Audio.Track;
using osu.Framework.Graphics.Textures;
using osu.Framework.Logging;
using osu.Game.Beatmaps;
using osu.Game.Beatmaps.Formats;
using osu.Game.IO;
using osu.Game.Rulesets.Osu;
using osu.Game.Rulesets.Osu.Difficulty;
using osu.Game.Rulesets.Osu.Objects;
using osu.Game.Skinning;

// Research-only command, using the official ruleset NuGet package.
// Input is one .osu in stdin, output is one JSON object. No media is loaded.
Logger.Enabled = false;
LegacyDifficultyCalculatorBeatmapDecoder.Register();
using var input = new MemoryStream();
Console.OpenStandardInput().CopyTo(input);
byte[] bytes = input.ToArray();
using var reader = new LineBufferedReader(new MemoryStream(bytes));
var beatmap = Decoder.GetDecoder<Beatmap>(reader).Decode(reader);
if (beatmap.BeatmapInfo.Ruleset.OnlineID != 0)
    throw new ArgumentException("Expected osu!standard");
var ruleset = new OsuRuleset();
beatmap.BeatmapInfo.Ruleset = ruleset.RulesetInfo;
var working = new LocalBeatmap(beatmap);
var calculator = ruleset.CreateDifficultyCalculator(working);
var attrs = (OsuDifficultyAttributes)calculator.Calculate();
var playable = working.GetPlayableBeatmap(ruleset.RulesetInfo);
Console.WriteLine(JsonSerializer.Serialize(new {
    sha256 = Convert.ToHexString(SHA256.HashData(bytes)).ToLowerInvariant(),
    version = calculator.Version,
    upstream_revision = "28c846b4d9366484792e27f4729cd1afa2cdeb66",
    package_version = "2025.1013.0",
    stars = attrs.StarRating,
    aim = attrs.AimDifficulty,
    speed = attrs.SpeedDifficulty,
    flashlight = attrs.FlashlightDifficulty,
    slider_factor = attrs.SliderFactor,
    max_combo = attrs.MaxCombo,
    geometry = playable.HitObjects.Cast<OsuHitObject>().Select(hit => new {
        kind = hit is HitCircle ? "circle" : hit is Slider ? "slider" : "spinner",
        time_ms = hit.StartTime,
        x = hit.StackedPosition.X, y = hit.StackedPosition.Y,
        radius = hit.Radius, stack_height = hit.StackHeight,
        end_x = hit.StackedEndPosition.X, end_y = hit.StackedEndPosition.Y
    })
}));

class LocalBeatmap(Beatmap beatmap) : WorkingBeatmap(beatmap.BeatmapInfo, null)
{
    protected override IBeatmap GetBeatmap() => beatmap;
    public override Texture GetBackground() => null;
    protected override Track GetBeatmapTrack() => null;
    protected override ISkin GetSkin() => null;
    public override Stream GetStream(string storagePath) => null;
}
