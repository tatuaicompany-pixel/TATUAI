param([string]$TextFile, [string]$Out, [string]$Voice = "Microsoft Maria Desktop", [int]$Rate = 0, [int]$SampleRate = 24000)
# Deterministic speech synthesis (Windows SAPI) for the fixed benchmark corpus. Text comes as SSML body in a UTF-8 file.
Add-Type -AssemblyName System.Speech
$body = [IO.File]::ReadAllText($TextFile, [Text.Encoding]::UTF8)
$fmt = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo $SampleRate, ([System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen), ([System.Speech.AudioFormat.AudioChannel]::Mono)
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$s.SelectVoice($Voice)
$s.Rate = $Rate
$s.SetOutputToWaveFile($Out, $fmt)
$lang = if ($Voice -like "*Maria*") { "pt-BR" } else { "en-US" }
$s.SpeakSsml("<speak version=`"1.0`" xmlns=`"http://www.w3.org/2001/10/synthesis`" xml:lang=`"$lang`">$body</speak>")
$s.Dispose()
