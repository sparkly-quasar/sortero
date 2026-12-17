# <img src="build/icon_1024.png" alt="" width="48" align="top"> Sortero

[![License: GPL v3+](https://img.shields.io/badge/License-GPLv3+-blue.svg)](LICENSE)

A free desktop app that tidies a DJ music collection. It finds duplicate
tracks, cleans up tags, files every track by genre, keeps your folders as
playlists, rebuilds Spotify and TIDAL playlists from the files you already
have, and gets a USB stick ready for Pioneer and Denon players, with a check
before you leave. Nothing is deleted, and every change can be undone. Runs on
macOS, Windows and Linux.

> **Sortero is free and open source, and every release is a free download
> while it's in development.** It's an independent project, built with the
> help of Claude Code, and it still has bugs: if you find one, please
> [open an issue](https://github.com/sparkly-quasar/sortero/issues).

### ⬇️ [Download Sortero (latest release)](https://github.com/sparkly-quasar/sortero/releases/latest) · [How to install](#install--update) · [What's new](#whats-new-in-v0356)

Ready-to-run for macOS, Windows and Linux. The app isn't code-signed, so your
computer warns you once on first launch; [the install steps](#install--update)
show you how to get past it.

![Sortero's Library screen, listing tracks with their key, BPM, energy and genre](docs/screenshots/library.png)

## The idea

The consensus among working DJs is that the *filesystem* should be shallow and
predictable, and the *software* should do the organising — crates and playlists
reference a track, they don't copy it. Sortero applies that:

- **One file per track**, at `<Genre>/Artist - Title.ext`, straight inside the
  collection folder
- **Playlists as pointers.** Every folder you have today — Spotify/Tidal vibe
  imports, gig sets — becomes an `.m3u8` in `_Playlists/` pointing at that one
  file. A track curated into five vibes is five playlist entries and one file.
- **Key, BPM and energy live in tags**, where rekordbox and Mixxx can sort them.
- **Nothing is deleted.** Extra copies go to `_Quarantine/`. Every operation is
  journalled and reversible from History.

## Screenshots

Taken on Linux with a sample collection of made-up artists.

**To do** lists what needs your attention, most useful first.

![To do](docs/screenshots/todo.png)

**Library** shows every track with its key, BPM, energy and genre.

![Library](docs/screenshots/library.png)

**Your playlists** lists every playlist Sortero can see, with what's in the
one you select and which of its tracks are missing.

![Your playlists](docs/screenshots/your-playlists.png)

**Streaming playlists** rebuilds a Spotify or TIDAL playlist from the files you
already have.

![Streaming playlists](docs/screenshots/streaming-playlists.png)

**Tidy up** gathers the tools for fixing the collection you already have.

![Tidy up](docs/screenshots/tidy-up.png)

**Clean tags** lists every change before anything is written.

![Clean tags](docs/screenshots/clean-tags.png)

**Duplicates** finds extra copies and picks one to keep.

![Duplicates](docs/screenshots/duplicates.png)

**Reorganise** previews the move into one genre-folder layout, keeping your
folders as playlists.

![Reorganise](docs/screenshots/reorganise.png)

**Gig prep** takes a set from playlists to a checked USB stick, one step at a
time, and ends with GIG READY.

![Gig prep](docs/screenshots/gig-prep.png)

## Layout it produces

```
DJ Collection/
  <Genre>/Artist - Title.ext           canonical home for every track
  Sets/<Set Name>/                     optional: gig folders kept as folders
  Albums/<Album>/                      full releases, left intact
  Mixes/                               recordings over 20 minutes
  _Playlists/*.m3u8                    every folder you had, as a playlist
  _Quarantine/                         duplicates and rejects, never deleted
  To Be Processed/                     tracks waiting to be analysed
  Processed/                           analysed and ready to file
```

`To Be Processed` and `Processed` are never reorganised.

**Genre detail** is a choice in **Tidy up → Reorganise the whole collection**. *Broad* gives a handful of wide
folders; *fine* keeps subgenres apart — `Techno (Peak Time)` separate from
`Techno (Hypnotic)`, `Deep House` from `Tech House`. Either way the layout stays
one flat level. Labels Sortero picked always get their own folder; a raw tag
value that matched no rule needs at least 8 tracks to earn one, so oddities like
`Mainstage` don't litter the tree.

**Split by energy** is an optional tick in the same place. When on, each genre
folder gains `Energy 1`…`Energy 10` subfolders, filed from the Mixed In Key
rating (`Techno/Energy 6/…`). Tracks with no rating — your own rips and
recordings — stay directly in the genre folder rather than in a catch-all.

## Finding your way around

A sidebar on the left, one job per screen. Each screen has a one-line summary
under its title, and an **ⓘ** beside the title for the longer explanation. The
main action is always the blue button at the bottom right, with **More** beside
it for the rest.

What **More** holds is the rest, though, not the point. If a screen has counted
something for you — tracks whose tags look backwards, duplicate copies waiting,
new music held back for you to place — the way to act on it sits next to the
button, with the number in it, rather than behind a menu you had no reason to
open.

| Screen | What it's for |
|---|---|
| **To do** | Home. Cards for the jobs worth doing, most useful first, each with one button: AIFF or WAV files whose header an older Sortero damaged (see [below](#aiff-and-wav-files-with-a-damaged-header)), analysed tracks waiting in `Processed`, tracks in `Unsorted`, tracks with no genre, tracks not analysed yet, tracks whose artist and title are the wrong way round, tags full of download-site spam. The number beside it in the sidebar is how many jobs there are. Last, and not counted as a job, a suggestion to [shrink lossless tracks to MP3](#shrinking-lossless-tracks-to-mp3) when that would free 100 MB or more, with how much it would save; **Keep my lossless files** puts it away for good. |
| **Add music** | Choose a folder or files. Analysed tracks go to the folder that already means their genre — yours if you have one. Anything missing a key lands in `To Be Processed`. Tracks with no genre to go on are **held back for you to place** instead of being dropped in `Unsorted`. Tracks already in the library are pointed out, not added twice. |
| **Library** | Every track in one list. The buttons above the table pick a list, each with how many tracks are in it: **All tracks**, **Needs a genre**, **Not analysed**, **No energy**, and **Other lists** for the rest (artist in the title, artist and title swapped, no artist, no BPM, low bitrate, lossless files and more). **Search** narrows it; click a column heading to sort. Select tracks and the toolbar above the table works on them: **Edit details**, **Artist & title** (swap them, take them from the title or the filename), **Genres** (look them up on Discogs, copy them from folder names, ignore tracks that never get one), **Send to analysis** and **Place one by one**. Set a genre at the bottom. **More** has the rest, including [shrinking lossless tracks to MP3](#shrinking-lossless-tracks-to-mp3). Your own set recordings are hidden unless you ask. |
| **Your playlists** | Every playlist Sortero can see in one list: its own in `_Playlists`, any `.m3u` or `.m3u8` inside your collection, and the ones added in Gig prep from other apps or watched folders. Each shows its track count and how many files are missing; click a column heading to sort. Select one to see its tracks, missing ones marked. **Add to gig set** puts it at the end of Gig prep's set. Sortero's own can be **renamed** or **deleted** (set aside in `_Quarantine`, and History brings it back); ones from other apps are only read, but one you added can be **taken off the list**. **More** also shows a playlist in Finder or Explorer, repairs broken links in Sortero's own, or rebuilds a playlist for each folder. |
| **Streaming playlists** | Rebuild a Spotify or TIDAL playlist against your local files from a link, a pasted tracklist or a CSV — all three offered together above the list. |
| **Set designer** | Build a set one track at a time. Pick a track and Sortero suggests what fits after it, from key, BPM and energy and the tracks your own playlists put together, with the reasons. Click a blend to see why it's rough, and **Find a bridge** for a track to play in between. Choose whether energy should build, hold or drop, follow a genre journey, or let key matter less; **Order set** puts the whole set in its smoothest order, along an energy shape, or along the journey. Save it as a playlist, or send it straight to Gig prep. See [Set designer](#set-designer). |
| **Gig prep** | Get a USB stick that plays on any Pioneer or Denon player, and check it before you leave. Tick the playlists you're playing, in set order; Sortero makes gig-safe copies of any track that won't play everywhere, then checks the main and backup sticks and ends with **GIG READY**. See [Gig prep](#gig-prep). |
| **Tidy up** | Tools for an existing collection: **Clean tags** (including which way round filenames read), **Fix wrong BPMs**, **Find duplicates**, **Place a folder's tracks by hand**, **Flatten release folders**, **Fix playlist links**, **Shrink lossless tracks to MP3** (with how much space it would save), and **Reorganise the whole collection**. Every tool previews before it changes anything. |
| **History** | Every operation, with undo, and the **safety net**. **Show log** reveals the detailed log. |
| **Settings** | Collection folder, update checks, Discogs token, Spotify and TIDAL accounts, and the setup guide. |

`Cmd-1`…`Cmd-9` (`Ctrl` on Windows and Linux) jump between screens, `Cmd-,`
opens Settings and `Cmd-R` reads the collection again. Sortero follows your
system's light or dark appearance.

## The analysis loop

Sortero works out genre, artist and title on its own, but not key, BPM or
energy — those come from an analysis tool. Sortero closes that loop:

1. **To do → "tracks not analysed yet" → Show them**, or **Library → Not
   analysed**. Select what you want.
2. **Send to analysis…** moves them into `To Be Processed`.
3. Run that folder through your analysis tool, saving the results into `Processed`.
4. **To do → Sort them…** files them by genre. That card appears whenever
   `Processed` has tracks waiting, and the setup guide files them as its first
   real step, so the loop closes even if you walk away mid-way.

Staged tracks remember the genre they came from. Analysis tools routinely strip
the genre tag when they re-encode, and without that memory every returning track
would land in `Unsorted` — on a real batch, 251 of 262.

Sortero doesn't care which tool wrote the tags — only that key and BPM are there.
Any of these work:

| Tool | Notes |
|---|---|
| **rekordbox / Serato / Traktor** | Already analyse on import. Free, and you probably have one. |
| **[Mixxx](https://mixxx.org)** | Free and open source on every platform. Built-in key and BPM detection. |
| **[Mixed In Key](https://mixedinkey.com)** | Paid. Widely considered the most accurate for key, and the source of the 1–10 energy rating. |
| **KeyFinder** | Open source, key detection only. |

> **If you use Platinum Notes, run it *before* analysing.** It re-encodes the
> audio, so mastering afterwards leaves key and energy tags describing a file
> that no longer exists — silently, with no error. Platinum Notes is entirely
> optional; it improves audio quality and writes no tags Sortero needs. For the
> loudness part alone, [MP3Gain](https://alternativeto.net/software/mp3gain/) or
> your DJ software's auto-gain is a free substitute.
>
> Already analysed and cued a track, then found it needs Platinum Notes? Note
> `needs Platinum Notes` in its comment and use **Tidy up → Platinum Notes for
> library tracks**. It copies the tracks to a queue next to your collection,
> checks what Platinum Notes writes (one real MP3 per track, no lower bitrate,
> the same length to within a second), and only then swaps each result in at the
> original's path. Mixxx keeps its cues, loops, grid, playlists and crates,
> tags Platinum Notes dropped are copied back, and any track whose length moved
> enough to affect its grid is listed for a check. One History entry undoes it.

Staging a track out of a set or vibe folder does **not** cost you that
curation. Before anything moves, Sortero writes the folder out as a playlist
and records which playlists each staged track belonged to. When the track is
filed back out of `Processed`, it rejoins exactly those playlists at its new
location. Matching is on artist and title, so it survives Platinum Notes
renaming the file *and* changing its format — an MP3 that comes back as FLAC
still lands back in its set.

Filing a track into its genre folder also **writes that genre into the file**.
Without it the folder knew the genre and the tag didn't, so rekordbox, Mixxx and
Sortero's own Library all still saw the track as untagged. An existing genre
tag is never overwritten.

## Artist - Title, or Title - Artist?

Sortero reads a filename like `Deadmau5 - Strobe.wav` as artist first. Plenty of
collections are the other way round, and reading those backwards puts the title
in the artist tag, files the track as `Strobe - Deadmau5.wav`, and sends the
wrong words to Discogs.

**Tidy up → Clean tags → Filenames are** settles it: `Artist - Title` or
`Title - Artist`. Everything that reads a name off a filename then follows it —
filling in missing tags, adding new music, repairing playlist links.

Sortero also works out which way your collection reads and says so next to that
choice. Nothing about one filename can tell it — `Strobe - Deadmau5` and
`Deadmau5 - Strobe` are the same two words — but a collection is not one
filename. Two kinds of evidence, strongest first:

- **What your tags already know.** If the right-hand half of a filename is an
  artist that *another* file's tags name, and the left-hand half is nobody,
  that file reads title-first. No file votes on the strength of its own tags,
  so a wrong assumption can't confirm itself, and a name whose halves are both
  known artists doesn't vote at all.
- **What comes back.** With no tags to go on — or every one of them backwards —
  the names still carry it: an artist recurs across a collection and a title
  recurs once. Mix and version wording is stripped before counting, because
  `Strobe - Extended Mix` looks exactly like an `A - B` name and isn't, and a
  side must carry at least three *different* recurring names to count, so one
  token repeating 13 times (a label, a bootleg tag) proves nothing.

Either way it takes at least 8 files and a clear majority before Sortero says
anything, and the note tells you which evidence it used, because a guess from
names alone is worth less than one your tags confirm. It only ever suggests:
the setting is yours, and a collection where nothing recurs gets no opinion.

For tags that are already in backwards, **Clean tags** carries a panel of its
own, headed *Artist and title the wrong way round*. It counts the tracks whose
tags look swapped and leads with whichever fix suits that count:

- **A few of them** — it offers *Show the 14 tracks*, which opens the Library
  filtered to exactly those, where you pick the ones you mean and swap those.
  Swapping everything is still there, as the quieter second option.
- **Most of them** — it offers *Swap every track…* first, because at that point
  the whole collection is the problem, and says how many of how many it can
  vouch for.

The filter behind that count cross-references real tags, so a file with no
metadata never appears in it and never needs to: nothing wrong is written to it
yet, and the order setting above handles it from here.

Whichever job you run, the screen names it — on the line above the list, on the
button, and in the question before anything is written, which also shows a few
of your own tracks as they will read afterwards:

```
Swap artist and title on 1,842 files?

  Kaskade - Atmosphere      becomes      Atmosphere - Kaskade
  Strobe - Deadmau5         becomes      Deadmau5 - Strobe
  …and 1,839 more.

1,804 of them look backwards to Sortero, so this fits.

You can undo this from History, and swapping twice puts it back.
```

That last line is not reassurance, it is arithmetic: the swap exchanges two
strings and nothing else, so running it twice returns the collection exactly
where it started. When the evidence *disagrees* — you ask to swap everything
and only three tracks look backwards — the same sentence says so instead.

**More** keeps **Read artist and title from the filenames again**, for when the
filenames are right and the tags are a mess.

A track with no artist or title tag at all is never swapped: there is nothing
written to put the wrong way round, and the name Sortero read off the filename
is already being read the way you asked.

## When there's no genre to infer

Sortero derives genre from tags and folder names. When a file has neither —
an analysis tool stripped the tag, or a Bandcamp rip never had one — there is
nothing to infer from, and it lands in `Unsorted`. **Library → Needs a
genre** is the way out: select a group and set it, or **Genres → Look up
selected on Discogs**.

Discogs needs no API token. Its free tier is rate limited, so lookups are paced
at 2.5s and cached on disk — re-running never asks twice. A free personal token
from discogs.com/settings/developer raises the rate to about one per second;
paste it into **Settings** if you're doing a big batch.

A long run reports as it goes: results fill the *Discogs suggests* column while it works,
the status line shows how many are done and roughly how long is left, and Stop
keeps everything already fetched. The cache is written throughout, so a stopped
or crashed run resumes where it left off rather than starting over. Queries are cleaned
first (`Track (Original Mix)_PN` → `Track`), which took the hit rate from 1-in-8
to 6-in-10 on a real batch. Only artist and title are sent.

Coverage is honest, not magic: well-known club tracks resolve, obscure Bandcamp
material often doesn't. For that tail, set it by hand — that's what bulk
assignment is for.

## Placing tracks by hand

Some tracks have nothing to infer a genre from — the analysis tool stripped the
tag, the rip never had one, Discogs doesn't know it. Sortero no longer quietly
files those into `Unsorted`. Add music **holds them back**, and the one-by-one
window (**Place held-back tracks…**, **Place one by one…** in Library, or
**Place them…** on the To do card) walks through them one at a time:

- every hint on screen: the genre tag, key and energy, the playlist it was
  staged out of, and Discogs styles if they've been looked up
- **Play** with a **scrub bar**: drag anywhere in the track, or jump ±15s
  past a long intro; space plays and pauses. AAC files (`.m4a`) can't be
  scrubbed and play from the start instead
- your collection's **real folders** to pick from — type to filter, or type a new
  name to create one
- your last nine choices on the number keys, and **Return** to file and move on

**Place a folder's tracks by hand** (Tidy up, or the File menu) does the same for a whole
folder already in your collection — say a Spotify or Tidal vibe playlist you
want spread across genre folders. It offers to save the folder as a playlist
first, which then follows each track as it's filed, so the set stays together
even once the folder is empty. Tracks come up in the folder's own order, the
folder itself isn't offered as a destination, and **Skip** leaves a track
where it is.

Choices are saved as you go, so closing half way loses nothing. Nothing moves
until you say so. Each track takes its folder's name as its genre, rejoins any
playlists it came from, and every playlist entry pointing at its old location
follows it. All of it is one undoable step in History.

## Sorting the Processed folder

**Sort them…** on the To do card, **Add music → Already analysed? Sort the
Processed folder…**, or **File → Sort the Processed Folder…** opens one window that deals with everything in `Processed`, in three groups:

- **Ready to file** — shows where each will go; one button files them. Anything
  still missing a key goes back to `To Be Processed`.
- **Choose a folder by hand** — no genre to go on; opens the one-by-one window.
- **Already in your library** — fresh copies of tracks you already have. Platinum
  Notes writes a new file and leaves the original, so the analysed version looks
  like a duplicate of its own original; before this, those were refused and sat
  in `Processed` forever. For each, choose **Replace library copy** (the new copy
  takes the old one's place, playlists follow, the old copy goes to `_Quarantine`),
  **Keep library copy** (the new one is set aside), or **Keep both**.

Sensible defaults are pre-chosen: identical audio keeps the library copy, a length
difference of more than three seconds keeps both (it may be another edit), and
otherwise the version you just processed replaces the old one. Tags the old copy
had and the new one lacks — genre, album, energy — carry over. Nothing is deleted,
and each group's action is its own undoable step.

## Your layout, not Sortero's

Sortero files genres at the top of the collection, which is how most people do
it by hand anyway, and a library already organised as `House/`,
`Techno/Hypnotic Techno/` is simply carried on rather than replaced. Intake
files a Tech House track into your existing `Tech House` folder, and a genre
that has no folder yet is created alongside yours.

A genre folder shares the top level with `Sets/`, `Albums/`, `Mixes/`,
`_Playlists/`, `_Quarantine/` and the two staging folders, so a genre that
would collide with one of those — a tag literally reading `Mixes` — is filed as
`Mixes (genre)` instead. Otherwise its tracks would be taken for recordings and
left alone forever.

Collections Sortero filed under `Tracks/<Genre>` before this are left where
they are, not split across two layouts. The next **Reorganise** moves them up
and removes the empty `Tracks/`; you see every move in the preview first, and
History undoes the lot. Folders are matched by name, so `Lez Dance` or `smooth vibes` — curation,
not genres — never swallow tracks just because they share a word with one.
The energy split's `Energy N` subfolders are part of the layout too: never
flattened away, and never mistaken for a genre.

## Flattening release folders

A hand-built library drifts into `Genre/Subgenre/Some EP/track`, and for DJing
the release folder is one more click. **Tidy up → Flatten release folders**
lists every folder holding tracks below its genre folder, and lifts the ones you
tick into that genre folder, removing the emptied release folder.

Folders of 60 tracks or fewer — a release — are ticked for you. Bigger ones,
like a whole label's archive or a Beatport top 100 dump, are listed but left
unticked. Filenames are kept; a clash gets a number rather than overwriting. The
release name can be kept in the Album tag, playlists follow the moved files, and
undo puts the release folders back exactly.

## Fixing wrong BPMs

Beat detection often locks on to the wrong pulse. Rolling percussion in
hypnotic techno makes a 140 track read as 93.33 (two-thirds), and a sparse one
reads as 70 (half). The number is precise, just scaled, so DJ software shows
it confidently and sync is useless.

**Tidy up → Fix wrong BPMs** checks the whole collection or one folder you
choose (remembered for next time). It looks only at tracks whose BPM is unusual for
their genre (a techno track at 93), listens to a minute of each, and suggests
a fix only when the audio's strongest tempo sits right on a whole multiple of
the current value: x2, x3/2 or x4/3, or the inverse. For x3/2 and x4/3 the
audio must also clearly prefer the new tempo, since a slow track with triplet
hats pulses at both. Genres without a typical tempo (downtempo, breaks,
hip-hop, disco) are never touched, and anything that isn't clear-cut is left
alone.

Before fixing anything you can listen: select a row and it plays from the
part of the track Sortero checked, with a scrub bar and ±15s. Tap along to
the kick (**Tap**, or **T**) and Sortero says whether your tempo matches the
fix or the current BPM. Tapping every other kick counts too. Leave out any
track that doesn't sound right. **Fix this track** corrects the selected one
and moves to the next; **More → Switch to fixing all tracks at once** turns the
button into one that fixes the whole list.

Mixxx keeps its own BPM and beatgrid and ignores the file's tag once it has
analysed a track, so fixing the tag alone changes nothing there. If Sortero
finds Mixxx's library it corrects that too, **while Mixxx is closed**. It
backs the library up first, moves the grid's first beat onto a kick where
needed, and locks the corrected BPM so a re-analysis doesn't bring back the
wrong one. Tags and Mixxx changes both undo from History.

## Streaming playlists

Paste a Spotify or TIDAL playlist link on the **Streaming playlists** screen and Sortero
matches each track against files you already own, then writes an `.m3u8`.

Connect an account (**Settings → Spotify and TIDAL**) to read playlists of any length. It
uses OAuth 2.0 with PKCE: you sign in on Spotify's or TIDAL's own website, so
Sortero never sees your password, and the tokens are stored in your OS
credential store. One-time setup is creating a free app at
[developer.tidal.com](https://developer.tidal.com) or the
[Spotify dashboard](https://developer.spotify.com/dashboard) and adding
`http://127.0.0.1:8899/callback` as a redirect URI.

Without connecting, Spotify links fall back to a public preview capped at 50
tracks, and TIDAL links need a connection. Pasting a tracklist as
`Artist - Title` lines, or loading a CSV export, always works.

## Set designer

**Set designer** helps you build a set one track at a time. Search for a track
to start, or use **Start from a playlist…** above your set. On the right is
what fits after the track selected in your set, or after the last one, best first, each with its reasons: "Next on the wheel
(8A → 9A)", "+2% tempo", "Energy 6 → 7", "You've played it next before".
Double-click one, or press Return, to add it.

What counts:

- **Key**, on the Camelot wheel. The same key, one step either way and the
  relative major or minor mix cleanly; a diagonal step, two steps up, or a
  semitone up (+7) work with care. Anything else is a key clash.
- **Tempo.** Within 1.5% is a free blend, and the score falls away to 8% apart.
  Half and double time count as the same tempo.
- **Energy**, from Mixed In Key's rating, judged against the way you choose:
  **Any**, **Build**, **Hold** or **Drop**.
- **Your own playlists.** Tracks you've put next to each other get a lift, and
  a pairing you've used before is kept even when the keys clash: you've already
  decided it works.

**Listen before you add.** Click a track in either list and the player under
them loads it, starting in the body of the track, past the intro. **Space**
plays and pauses, and **Intro**, **Body** and **Outro** jump to the start, the
middle and the last minute, so you can hear how your last track ends and how a
suggestion begins. While one plays, picking another plays that one instead:
press ↓ to go down the suggestions listening. Leaving the screen stops it.

Key clashes and tempo jumps are otherwise left out of the suggestions. Type in
**Search** to add any track; the best fits come first. A track with no key,
BPM or energy tag scores neither up nor down, so the suggestions are only as
good as your [analysis](#the-analysis-loop).

**Blend** marks how well each track in the set follows the one before:
Smooth, OK, Rough or Clash. Click a track and the note under the set says why,
part by part: "Key clash (8B → 1A): the keys are far apart on the Camelot
wheel…", "+2% tempo", "Energy: not judged, one of them has no energy
rating". The count above the set says how many rough blends are key clashes
and how many are tempo jumps.

**Find a bridge.** Select a track whose blend in is rough and press **Find a
bridge**: on the right are tracks to play between it and the one before, best
first. A bridge is judged by its weakest step, and where no single track can
close the gap (a climb from 124 to 140 BPM, say) Sortero offers two. Tracks
that share a genre with either end come first, and every bridge track has a
key and a BPM tag. Double-click one to put it in.

**Key matters less.** For percussive, drone-led music, where there's little
for keys to clash with and analysers often guess them: tempo and energy count
for more, and unrelated keys alone no longer make a clash. A tempo jump still
does.

**Genre journey.** For a set that moves through genres: minimal house, then
minimal techno, then hypnotic techno, say. Sortero reads the stages from where
each genre sits in your set, and shows them above the lists; **Stages…** lets
you set them by hand, and give two genres the same stage to play them
together. Moving on a stage scores up, going back scores down, and bridges
come from the genres in between. It's only as good as your genre tags: Tidy
up's genre tools fill them in from Discogs, at that level of detail.

**Order set** puts the whole set in the order that flows best, or along a
shape: **Build up**; **Build, peak, land**; **Waves**; or **Genre journey**,
which keeps each genre together in the journey's order. **Keep the opener**
leaves your first track first, and **Undo order** puts the old order back,
keeping any tracks you've added or taken out since.

**Save as playlist…** writes the set to `_Playlists`, and History can undo it.
**More → Send to Gig prep…** saves it and adds it to the end of your gig set.
The set you're working on is remembered between launches.

Everything comes from the tags already in your files: nothing is uploaded and
no audio is analysed.

## AIFF and WAV files with a damaged header

AIFF and WAV files keep their tags in a chunk inside the file, which is where
rekordbox and Mixed In Key write them. Sortero up to 0.20.0 wrote tags to the
front of these files instead, so they started with `ID3` where every player
expects `FORM` or `RIFF`. Forgiving players skip over it; stricter ones may
refuse the file. It also hid the tags in the chunk from Sortero, so a track
Mixed In Key had analysed could show up as not analysed.

Sortero now writes into the chunk, and **To do** lists any file already
affected. **Repair…** moves the stray tag inside the file, keeping the newer
value wherever the two disagree, and leaves the audio untouched. The damaged
original is set aside in `_Quarantine/damaged headers`, and History undoes it.

## Gig prep

A gig stick has to play on whatever players the venue has, and the time to find
out it doesn't is before you leave. **Gig prep** is one checklist of five steps.
Only the step you're on is open, with its one button; finished steps shrink to a
tick and a line (**Show** opens one again), and steps you haven't reached yet
are just a title.

![Gig prep's first step: the playlists on the left, your set in play order on the right](docs/screenshots/gig-prep-set.png)

1. **Your set.** Tick the playlists you're playing; they line up on the right,
   in play order, where ↑ and ↓ move them. **Add playlists…** brings in ones
   you have elsewhere:
   - **Playlist files** (`.m3u`, `.m3u8`) exported from rekordbox, Traktor,
     Mixxx, VirtualDJ or Apple Music, one at a time, or a **watched folder**
     whose playlist files are listed afresh each time, so new exports turn up
     by themselves. Playlist files anywhere inside your collection are found
     too (turn that off from the same menu).
   - **A folder of tracks**, played in filename order, so number the files
     (`01`, `02`, …) to set it.
   - **Playlists from a rekordbox XML** (in rekordbox, *File → Export Collection
     in xml format*), picked from rekordbox's own folders.
   - **Playlists and crates from Mixxx**, read straight from its library. A
     crate has no order of its own, so it plays in filename order.
   - **Playlists from iTunes or Music**, smart playlists included, read from
     the library XML that rekordbox reads too. Turn it on in Music under
     *Settings → Files → Share Library XML with other applications* (in iTunes,
     *Preferences → Advanced*). Sortero finds the file where Music or iTunes
     keeps it, or asks for it. A smart playlist plays whatever its rules match
     now, and a playlist you rename or move to another folder is still found.
     Tracks that are only in the cloud have no file, so they're left out.
   - **Playlists from Navidrome**, smart playlists and ones made on your phone
     included, asked of the server each time, in Navidrome's order. Sortero
     looks for Navidrome on your Tailscale network by itself, or you type the
     server's address; then you log in once, and the login is kept in the
     system's keychain. Each track is found in your collection by its path in
     Navidrome's library, so the collection and Navidrome's music folder should
     be the same folder (synced is fine). The server has to be reachable when
     you prep.

   Sortero only reads these, and reads them again each time, so a change made
   in the app they came from is picked up. The × takes one off the list; the
   playlist itself isn't touched. **Clear set** unticks everything, for the next
   gig, and **Undo** puts it back, progress and all. Neither the playlists you
   added nor the copies already made go anywhere.
2. **Make the tracks gig-safe.** Sortero checks every track as soon as you get
   here, against what Pioneer's and Denon's own manuals say the players read,
   and lists the ones that won't play everywhere and why. *For every Pioneer or
   Denon player* (the default) allows only what every Pioneer player from the
   CDJ-900 and CDJ-2000 to the CDJ-3000X and OPUS-QUAD plays, and every Denon
   player from the SC5000 and SC6000 to the PRIME and SC LIVE units; **Change**
   picks *Any Pioneer player*, *Any Denon player* or one player, and MP3 320
   kbps or 16-bit AIFF copies. Denon's guides leave some limits out (MP3 and AAC
   sample rates, folder depth, partitions), and Sortero doesn't guess at them;
   the sources are in [docs/research](docs/research/denon-engine-dj.md).
   **Make copies** puts gig-safe copies in a *Gig Library* folder next to your
   collection. Tracks that already play are used as they are, and your
   originals are never changed. Every tag comes across, including Mixed In
   Key's cue points and beat grid; artwork too big for older players is shrunk.
   A file that is already lossy is decoded to AIFF rather than encoded lossy a
   second time. Copies are remembered, so the next gig only converts what's new.
3. **Main stick.** The step asks one thing, *How do you want to make it?*,
   and its button follows the answer: *Sortero writes it*, *Export it
   yourself* from rekordbox or Engine DJ, or *No main stick* (the folders stick
   only, which Pioneer and Denon players browse by folder, and which also suits
   a laptop running Serato). The first two follow the players chosen in step 2:
   *Sortero writes it* says which libraries it writes for them (rekordbox's and
   Engine DJ's for Pioneer and Denon players, rekordbox's alone for Pioneer
   players), *Export it yourself* names the app they need (rekordbox for
   Pioneer, Engine DJ for Denon), and **Change players** opens step 2 to choose
   others. Below that, one line says how
   many tracks have cue points and beat grids, and **Change…** opens a window
   listing where they come from.

   *Sortero writes it* (the default): **Write the main stick…** puts the set
   on the stick itself, no rekordbox needed (it works on Linux too, where rekordbox doesn't
   run): it copies tonight's tracks to the stick and writes both libraries
   Pioneer players read, the Device Library (`PIONEER/rekordbox/export.pdb`,
   every player since the CDJ-900) and OneLibrary (`exportLibrary.db`, which
   the CDJ-3000X, XDJ-AZ, OPUS-QUAD and OMNIS-DUO read instead), plus each
   track's analysis files: the playlists numbered in set order, BPM, key, beat
   grids, hot cues (named, in the default colours), memory cues, loops,
   waveforms (the overview and the scrolling detail, in colour and three-band
   for the players that show them) and each track's embedded artwork. Then it
   checks the stick. Cues come
   from your rekordbox library if you add an XML export of it in the cue points
   window (Mixed In Key's `rekordbox.xml` works too), then from Mixed In Key's
   analysis in the files themselves, then from Mixxx. A stick that already
   holds a rekordbox or Engine DJ library Sortero didn't write isn't written
   over unasked: **Replace it with tonight's set…** deletes that library and the
   music it lists, and nothing else, once you've said yes. Running it again
   replaces only what Sortero put there. **This is new and hasn't been
   confirmed on a real player yet**, so bring a second stick you trust until it has. (An
   XDJ-RX2 showed nothing on sticks from before v0.35.4, which left out the browse menu
   rekordbox's library carries; v0.35.4 writes it, and the stick check now looks for it.)

   When Denon players are among tonight's, it also writes the Engine DJ library they
   read (`Engine Library/Database2/m.db`), pointing at the same audio under
   `Contents/`, so one stick carries both makers' libraries: the playlists in set order,
   BPM, key, beat grids, up to 8 hot cues and 8 loops per track (memory cues fill the
   pads hot cues leave free), the overview waveform and artwork. Engine lists a track
   once per playlist, so a set that plays a track twice loses the repeat there, and Gig
   prep says so. **The Engine DJ library hasn't been tried on a real Denon player
   yet.** Still open until it has: whether players on Engine OS 4.x and 5.x accept a
   library Engine DJ didn't write, whether cues land on the beat on MP3s, and whether
   the players need Engine's other database files. It writes schema 3.0.2 (Engine DJ
   4.5 and 5), transcribed from [libdjinterop](https://github.com/xsco/libdjinterop),
   whose blob layouts it follows too, with
   [rb2engine](https://pypi.org/project/rb2engine/)'s conventions for the grid and the
   cue pads, and checked against a library a Denon player wrote itself: the same
   schema, the same layouts, and artwork kept as Engine keeps it; see
   [docs/research](docs/research/writing-engine-library.md). An Engine library that
   Engine DJ wrote, or has since added to or upgraded, is only replaced when you
   ask (see above).

   The writers are ports of [openboxxx](https://github.com/sparkly-quasar/openboxxx)'s
   (`export.pdb`, laid out page by page like a real rekordbox export) and
   follow [rbxport](https://github.com/chrisle/rbxport)'s (OneLibrary, and
   the analysis files' layout and waveforms, which it measured against
   rekordbox's own). The waveforms are approximations of rekordbox's: close
   in shape and colour, not identical.

   *Export it yourself*: **Save the set for rekordbox or Engine DJ** writes a rekordbox XML of the same set, and the step shows how
   to get it onto the stick: into rekordbox 7.2.11 or later, which writes both
   libraries; for Denon players, Engine DJ imports the same XML, cues
   included, and its Sync Manager exports it. Until Sortero's own Engine DJ
   library has been proven on a Denon player, this is the tried way for them.

   *No main stick*: **Use only the folders stick** makes the folders stick
   (step 4 here) the only one: it's no longer optional, and **GIG READY** waits
   for it instead. Open the step again to choose another way after all.

   Either stick, the main one or the folders one, is looked at as soon as you
   choose it, under *The stick* in its step: what's on it (empty, a set Sortero
   wrote and when, with its playlists, a library Sortero didn't write, the
   folders backup, other files, free space) and what writing will do to it. One
   the players can't read (exFAT, say) is offered **Format it as FAT32** before
   anything is copied; a main stick holding a library Sortero didn't write is
   offered **Replace it with tonight's set…**, or *Export it yourself* to add
   tonight's playlists to that library instead.

   Then **Check the main stick…**: the file system and
   partitions (FAT32 on one MBR partition is what every player reads), that a
   library the players read is on it (either rekordbox's or Engine DJ's will
   do; the missing one is a warning) and that tonight's playlists are in each
   one it can open, that every track the rekordbox and Engine DJ libraries list
   is on the stick, every file's format, every file decoded from start to finish,
   and FAT32 name and size limits. Both stick steps, main and backup, carry
   **Eject** (the step's own stick by name when it's plugged in, otherwise
   **Eject a stick…** to choose one; never while Sortero is writing, and never
   the drive with your music) and **Format a stick as FAT32…**, which lists the
   sticks it may erase and asks you to type the name before it does. With MP3 copies, the cue
   points window has **Move cues 25 ms later on MP3 copies**, for players that
   start an MP3 late, with how to tell whether you need it. Once a stick has
   been checked,
   **Faster check (doesn't play every track)…** checks it again without
   decoding every file.
4. **Backup stick** (recommended, not required). Writes each playlist as a
   numbered folder, its tracks numbered in set order (`01 Warmup/01 Artist -
   Title.mp3`), so a player browsing folders (Denon players' Library → Folder
   works the same), or a laptop running Serato, Traktor or any other DJ
   software, finds the next track fast if the main stick fails. Running it
   again brings the stick up to date: what's already there is left alone,
   tracks no longer in the set are removed, and files Sortero didn't put on the
   stick are never touched. macOS `._` files are cleared, and the stick is
   checked straight afterwards, every file compared with its original.
5. **Ready to leave.** **GIG READY** once the main stick passes (or the folders
   stick, when the main stick was skipped), with each
   stick's name and when it was checked. A stick that passes opens this step
   straight away, with anything the check found worth a look listed under
   *Worth a look*, and **Eject the stick** (or **Eject both sticks**) while a
   checked stick is still plugged in. It's
   remembered: open Sortero the next morning and it still says so, until the
   set changes. A check that finds a problem says *Not ready yet*, with what
   to fix first.

![Gig prep with every step done: GIG READY](docs/screenshots/gig-prep.png)

Formatting erases a stick as one FAT32 partition on an MBR map, on macOS,
Windows and Linux. It's offered when a stick you choose to write can't be read
by the players or holds another app's library, and as a button when a check
finds the stick itself is the problem. Only removable or USB disks are offered, never an internal disk,
the disk the system runs from, or the disk your collection or gig library is
on, even an ejected one that's still plugged in. It shows the disk and its
size, and erases only once you type the stick's name. Just before erasing it
reads the disk again, and stops if it isn't the stick you chose.

On a Mac it runs `diskutil`, and shows you the exact command. Windows' own
tools won't make FAT32 above 32 GB, and Linux's need dosfstools, so on those
two Sortero writes the file system itself, laid out the way Windows would
(32 KB clusters above 32 GB). Erasing a disk needs administrator rights: Windows
asks through its usual prompt, Linux through polkit (`pkexec`), and only that
one step runs with them.

The same check runs from a terminal:

```bash
python -m sortero.gig.verify /Volumes/GIG [--player cdj-2000|sc6000|denon] [--quick]
```

Gig prep uses ffmpeg, and the ready-to-run app carries its own: a small build
with only what Sortero needs (`build/ffmpeg/build.sh`). Running from source, it
uses that build if you've made one, or the ffmpeg on your PATH
(`brew install ffmpeg` on a Mac).

## Shrinking lossless tracks to MP3

**Tidy up → Shrink lossless tracks to MP3** makes the collection smaller. It's
also in **Library → More** for the tracks you've selected, and To do suggests
it, with how much space it would save, once that's 100 MB or more. It's this: FLAC, WAV, AIFF and Apple Lossless tracks, at any sample rate or bit
depth, become MP3 320 kbps at 44.1 kHz, beside where they were and under the same
name. It works on the tracks you selected, or the whole collection if none are
(**Library → Other lists → Lossless files** lists them). MP3s and other lossy files (AAC, Ogg
Vorbis, Opus) are left alone: encoding them again loses quality and often makes
them bigger.

- **A preview first.** Every track, its format, its size now and as an MP3,
  and the total saved. Nothing changes until you start.
- **Every tag comes across**: artist, title, key, BPM, energy, comments, Mixed In
  Key's cue points and beat grid, and the artwork exactly as it was.
  MusicBrainz and AcoustID IDs are written the way MusicBrainz Picard writes them
  in an MP3, so Picard, Navidrome and other apps that read them find them. Hi-res
  audio is resampled with the SoX resampler and dithered, as Gig prep does.
- **Each MP3 is checked before its original moves**: it has to decode from start
  to finish, be as long as the original, and read back the same artist, title,
  key and BPM. A file that fails stays as it was.
- **The originals move to an archive** outside the collection
  (`<collection> - Originals` unless you choose another folder), in the same
  folders they had. Your Sortero playlists follow the MP3s, and so does Mixxx's
  library, cue points, loops and beat grid included (rescaled when the sample
  rate changes), as long as Mixxx is closed.
- **rekordbox's library still points at the originals.** The tracks show as
  missing in rekordbox until you relocate them to the MP3s there. Check one
  track's cues afterwards: an MP3 can start a few milliseconds later than its
  original in some players.
- **Navidrome** (and Subsonic apps on top of it, like Amperfy) should see each
  MP3 as the same track, play counts, stars and playlists included: when a file
  goes missing, Navidrome matches it by its tags, then by its persistent ID, then
  by its path without the extension, and Shrink keeps folder and name the same.
  Let Navidrome scan before retagging anything; `navidrome missing list` shows
  any it didn't match, and `navidrome missing fix` moves their history across.
  **Keep the archive out of every folder Navidrome scans.** If it can see the
  originals in their new place, every tag the same, it takes them for the
  tracks it knew, and lists the MP3s as new tracks without their history. The
  same goes for Plex, Jellyfin and other music servers. The Shrink screen says
  so beside the archive folder, with **Change…** to pick another.
- **It's one entry in History**, so all of it can be undone, until you delete
  the archived originals. The Shrink screen lists each archive with **Delete
  them…**, which asks you to type DELETE, keeps any original whose MP3 has gone,
  and frees the space for good.

## Why energy ends up in Grouping

Mixed In Key writes `Cm - Energy 6` into the **comment** field. The key half
usually also reaches `TKEY`, but the energy half is stranded somewhere no DJ
software can sort on. Sortero copies it to **Grouping** as `5A - Energy 6`
(Camelot + energy), which rekordbox and Mixxx expose as a sortable column.

## First run

A setup guide walks you through choosing your collection folder, reads it, and
explains the analysis loop. It appears once; after that Sortero opens straight
onto To do. Reopen it any time from **Help → Setup Guide…** or Settings.

**Help → Check for Updates…** compares your version against the latest GitHub
release. If there's a newer one, Sortero offers to **download,
install and relaunch** in one step: Sortero fetches the build for your platform, hands the swap to a
small helper, quits, and reopens on the new version.

The helper waits for Sortero to exit before touching anything, keeps the old
copy aside until the new one is in place, and puts it back if the move fails —
a failed update never leaves you without an application.

Two caveats. Running from source it won't self-update, and points you at the
new code instead. And macOS asks permission before one app modifies another in `/Applications`; if it's
refused, allow Sortero under **System Settings → Privacy & Security → App
Management**, or keep Sortero somewhere in your home folder.

It can also check automatically on launch (at most once a day) — toggle that in
Settings.
## What's new in v0.35.6

Compared with v0.18.0, v0.35.6 adds what's below. Since then, up to the
current version, **v0.42.0**, Sortero has gained a new
[Set designer](#set-designer) screen that suggests what fits after each track
in a set, from key, BPM, energy and your own playlists, says why, and puts a
set in the order that flows best. Gig prep's main stick now carries an Engine
DJ library for Denon players alongside rekordbox's, says what's on a stick and
what writing will do before anything is written, can replace a library
Sortero didn't write, and names each stage while it writes. Library shows its lists
as buttons with their counts, and the tools for the selected tracks above the
table, where they used to hide in a menu. Shrink to MP3 is in Tidy up, and To
do says how much space it would save. Gig prep's main stick step
asks one question, *How do you want to make it?*, with one button that follows
the answer, and the cue point options move to a window of their own. It can
also skip the main stick for a folders stick alone, which Pioneer and Denon
players browse by folder, and offers to format a stick the players can't read
before anything is copied to it. A stick that passes its check opens *Ready to
leave* straight away, with **Eject the stick** right there. Gig prep takes
playlists straight from Navidrome, smart ones included, and puts beat grids on
the kick in rekordbox. Clean tags finds labels and "Various Artists" in the
artist tag. Checking a stick no longer leaves macOS's hidden "._" files on it,
which a stick rekordbox called corrupted had. Gig prep starts from the stick:
it notices one being plugged in, and its steps sit in a row across the top,
with the playlists in tabs for each app they come from. Set designer's new Arc
tab draws the set as it plays, coloured by key with its energy as a line, and
a track moves by dragging its block. An optional Booth look in Settings makes
Sortero dark like a mixer, with keys in their wheel colours and energy as a
level meter. Tracks already cued in Mixxx can go through Platinum Notes from
Tidy up, and come back at the same path with their cues and grids.

**Gig prep**, a new screen: one checklist from your playlists to a USB stick you
can trust at the venue.
- Profiles for Pioneer and Denon players: what each one reads off a stick.
- Playable copies of only the tracks a player can't play. A small ffmpeg comes
  with the app, so this works out of the box.
- The main stick written by Sortero itself, no rekordbox needed: both
  libraries Pioneer players read, with your playlists, beat grids, cue
  points, waveforms and artwork. Writing it again only redoes what changed.
  Or a rekordbox XML of the set.
- An optional plain-folder backup stick, with a button to eject the main
  stick first when there's only one USB port.
- Safe formatting of a stick on macOS, Windows and Linux, at any size, and a
  **GIG READY / NOT READY** check before you leave.
- Playlists from anywhere: Sortero's own, playlist files, watched folders, any
  playlist file inside your collection, a rekordbox XML, or Mixxx.

**Shrink to MP3.** Lossless tracks become MP3 320 with their tags kept. The
originals wait in an archive outside your collection until you're sure.

**Cleaner tags**
- Titles with the artist in them ("Nora En Pure - Sphinx" becomes "Sphinx"),
  filling in a missing or partial artist tag from the title.
- Titles that name a different artist from the tag ("Hraach - Una Mattina",
  tagged as by Dalal), listed with the result shown, so you fix the ones you
  pick.
- Artist tags holding a record label, "Various Artists" or a release's whole
  artist list, with the real artist in the title ("Rayzeh" / "RamouQ - Shifty
  Distant"). Sortero spots them from the release, not the filename, moves the
  artist out of the title, keeps the label as Label, and gives every track of
  the release one Album Artist so music servers like Navidrome keep it as one
  album. Filenames are never changed. A title like "Haze - C - Can't Sleep" is
  yours to pick.
- Artists spelled more than one way (Schwarzwalder and Schwarzwälder) spelled
  one way everywhere, with a window to check and correct the spelling Sortero
  picks.
- Right-click a track in Library to edit its artist, title, album, album
  artist or label.
- AIFF and WAV tags written inside the file, with a repair for files written
  the old way, and MusicBrainz and AcoustID IDs written into MP3s the way
  Picard does.
- Tracks that should never have a genre can be left out of the genre checks.

**Duplicates.** Keep each track in one folder: the set it was also in keeps it
as a playlist entry. You can choose which copy stays.

**Clearer next steps.** To do cards open Clean tags on just the problem they
name. Library lists that need a decision say what to do and show each track's
new artist and title before anything is written. Shift+↑ and Shift+↓ select a
run of tracks in any list.

**Housekeeping**
- After analysis, Sortero offers to clear the originals left behind in
  'To Be Processed'.
- Settings can empty `_Quarantine`.
- Rescans after a change take a fraction of a second instead of several, since
  only files that changed are read again.

**Fixes.** The main stick now carries the browse menu Pioneer players need to
show its tracks (an XDJ-RX2 showed none without it), its library matches
rekordbox's in one more header field players check, and tracks that needed a
gig-safe copy are no longer left off it when the playlists file was made before
the copies. Before writing it, Gig prep says which playlists would go on missing
tracks, such as an old playlist pointing at files that aren't there any more. Writing the backup stick no longer risks deleting a real track whose
name starts with "._". On Windows, a one-click update now replaces the old copy
instead of leaving the new one in a subfolder and reopening the old one, and no
blank command window opens over Sortero while it updates. Copies from before
v0.35.2 still have the old updater, which leaves the new version in a
**Sortero** folder inside the old one: double-click **Sortero.exe** in there
once, and it finishes the update itself (see
[Install & update](#an-update-that-didnt-finish-on-windows)).

What's planned next is in the [roadmap](ROADMAP.md).

## Install & update

There are two ways to run Sortero. Both have every feature.

- **Download it:** the ready-to-run app for macOS, Windows and Linux, from the
  **[latest release](https://github.com/sparkly-quasar/sortero/releases/latest)**.
  Every release is free while Sortero is in development, and it updates itself
  in one click.
- **From source:** see
  [Building from source](#building-from-source).

On the release page, open **Assets** and download the zip for your computer:

| Your computer | Download |
| --- | --- |
| Mac (Apple Silicon or Intel) | `Sortero-macOS-universal2.zip` |
| Windows (64-bit) | `Sortero-windows-x86_64.zip` |
| Linux (64-bit) | `Sortero-linux-x86_64.zip` |

The app isn't code-signed, so your computer warns you once on first launch.
The steps below get you past it.

### macOS (Apple Silicon and Intel)

1. Download **`Sortero-macOS-universal2.zip`** and double-click it to unzip.
2. Drag **Sortero.app** into **Applications**, or anywhere in your home folder.
3. Open Sortero. macOS refuses because the app isn't notarised: click **Done**.
   The icon may bounce in the Dock without a window appearing.
4. **If the icon is still in the Dock, quit it** (right-click → Quit, or
   Force Quit from the Apple menu).
5. Go to **System Settings → Privacy & Security**, scroll down to Security, and
   click **Open Anyway** next to *"Sortero" was blocked*.
6. Open Sortero again and click **Open**. You only do this once per download.

Step 4 matters: the blocked launch leaves a stuck process behind. While it's
running, opening Sortero again just brings that stuck copy to the front instead
of starting a working one.

On macOS 15 Sequoia and later, right-click → Open no longer gets past the
block, so use step 5. In Terminal, this does the same thing:

```bash
xattr -dr com.apple.quarantine /Applications/Sortero.app
```

### Windows

1. Download **`Sortero-windows-x86_64.zip`**.
2. Right-click it → **Extract All…**, and pick a folder in your own user
   space to keep it in, such as `Documents`. Not `C:\Program Files`: Sortero
   can't update itself there. Run Sortero from the extracted folder, not from
   inside the zip.
3. Open the **Sortero** folder and double-click **`Sortero.exe`**.
4. Windows shows **"Windows protected your PC"**: click **More info**, then
   **Run anyway**. You only do this once.
5. To find it again easily, right-click `Sortero.exe` → **Pin to Start**, or
   **Send to → Desktop (create shortcut)**.

Keep `Sortero.exe` inside its folder. It needs the files next to it.

#### An update that didn't finish on Windows

Before v0.35.2, Sortero's updater on Windows couldn't move its own folder out
of the way. It downloaded the new version, put it in a **Sortero** folder
inside your old one, and reopened the old version. To finish:

1. Open the folder Sortero is in, then the **Sortero** folder inside it.
2. Double-click **Sortero.exe** there.
3. Say yes when it offers to finish the update. It puts itself in place of the
   old copy, closes, and opens again. Your shortcuts keep working, and your
   music, playlists and settings aren't touched.

If it doesn't offer, the copy in there is v0.35.2, from before this repair.
Choose **Help → Check for Updates…** in it and update: that update works, and
the new version then offers to finish.

### Linux

1. Download **`Sortero-linux-x86_64.zip`** and unzip it:

   ```bash
   unzip Sortero-linux-x86_64.zip -d ~/Applications
   ```

2. Run it:

   ```bash
   ~/Applications/Sortero/Sortero
   ```

If it doesn't start, install Tk (`sudo apt install python3-tk` on
Debian/Ubuntu, `sudo dnf install python3-tkinter` on Fedora) and try again.

### Updating

**Help → Check for Updates…** compares your copy with the latest release, and
Sortero downloads, installs and relaunches the new version in one step. A copy
from v0.36 to v0.41.0 asks for a Supporter licence instead: download the latest
release by hand once, and it updates itself from then on. Details are under
[First run](#first-run).

**Beta builds.** Sortero asks once whether you'd like betas too, and you can
change your answer any time with **Offer beta builds** in Settings. Betas
(`v0.34.0-beta.1`) bring new features before they're released. They can have
bugs, so before a gig bring a stick you've checked with a release build too.
A beta tester is still offered the final release once it's out, and unticking
the box goes back to releases only, from the next release newer than the beta
you have. Betas are published as pre-releases, which nothing else offers.

**Your collection and history are safe either way.** Sortero never stores
anything inside the app. Your music stays in your collection folder, and the
journals that make every change reversible live in your app-data folder
(`~/Library/Application Support/Sortero` on macOS, `%APPDATA%\Sortero` on
Windows, `$XDG_DATA_HOME/sortero` on Linux). Replacing or deleting the app
never touches them.

### Building from source

```bash
python3.12 -m venv .venv
./.venv/bin/pip install -U pip mutagen kaitaistruct keyring certifi pygame-ce pyinstaller
./.venv/bin/python build/build_app.py
```

Requires Python 3.12 with Tk — `brew install python-tk@3.12` on macOS,
`apt install python3-tk` on Debian/Ubuntu; the Windows installer includes it.

To put ffmpeg inside the app as the release builds do, build it first (a few
minutes; needs a C compiler, cmake and, on Intel and Linux, nasm):

```bash
bash build/ffmpeg/build.sh
```

`build_app.py` picks it up from `build/ffmpeg/out`. On Windows, run the script
in an MSYS2 MINGW64 shell.

A **universal2** macOS build needs a universal2 Python (the python.org
installer ships one; Homebrew's is single-architecture):

```bash
./.venv/bin/python build/build_app.py --universal2
```

The script checks the interpreter first and tells you if it can't. Release
builds run in GitHub Actions, where `setup-python` provides a universal2
interpreter — see `.github/workflows/release.yml`.

### Running without building

```bash
./.venv/bin/python run.py
```

### Running the tests

```bash
./.venv/bin/python -m unittest discover tests
```

The tests make their own small audio files and never touch your collection or
app data. One test needs ffmpeg and is skipped without it.

## Safety net

For a first big reorganisation, turn on the safety net (**History → Turn on…**,
or **Safety Net → Turn On Safety Net…**). Everything you do from then on is
recorded into a single restore point, saved continuously as a `.bak` file, and
an orange banner keeps count of what has changed.

- **Keep changes** — make it permanent and delete the backup. Individual
  operations stay in History and can still be undone one at a time.
- **Undo everything** — put the collection back as it was.
- **Save Backup As… / Load a Backup and Undo It…** — the `.bak` is portable and
  self-contained, so it can undo the work from a different machine or after
  reinstalling.

The backup holds no audio, only the log: every move, and every tag change with
its previous value. That's enough to reverse everything, because none of these
operations ever delete a file.

Reverting restores the folder structure exactly and puts every tag value back.
Files whose tags were edited won't be byte-identical afterwards — rewriting an
ID3 tag rebuilds the tag container's padding and frame order. The audio streams
are bit-identical; verified with a decode-and-compare.

## Supporting Sortero

Sortero is free while it's in development, so there's nothing to buy. The
best support right now is trying it and
[reporting what goes wrong](https://github.com/sparkly-quasar/sortero/issues).
If you bought a Supporter licence earlier: thank you. Your copy keeps working
and updating as before.

## Safety

- Previews before every change; nothing moves until you confirm.
- Journals live alongside your other app data: `~/Library/Application Support/Sortero`
  on macOS, `%APPDATA%\\Sortero` on Windows, `$XDG_DATA_HOME/sortero` on Linux.
- Duplicate removal is quarantine-only — Sortero never calls `unlink` on your music.
- Back up before the first big reorganisation anyway — or use the safety net.

## License

GPL-3.0-or-later — see [LICENSE](LICENSE).

Gig prep reads rekordbox's export.pdb with a parser generated from
[crate-digger](https://github.com/Deep-Symmetry/crate-digger)'s format description, used
under MPL-2.0 (see `sortero/vendor/rekordbox_pdb.py`), on the MIT-licensed
[kaitaistruct](https://pypi.org/project/kaitaistruct/) runtime.

The ready-to-run app includes ffmpeg and ffprobe built from
[FFmpeg](https://ffmpeg.org) with [LAME](https://lame.sourceforge.io) and
[soxr](https://sourceforge.net/projects/soxr/); together they're GPL. Their
licences and the exact sources sit beside them in the app's `ffmpeg` folder,
and `build/ffmpeg/build.sh` rebuilds them.

Sortero links [mutagen](https://mutagen.readthedocs.io/), which is GPL-2.0-or-later,
so distributed builds have to be GPL-compatible. keyring is MIT, and PyInstaller
is GPLv2 with a linking exception that does not constrain the bundled app.
