import os
import re
import yt_dlp
from termcolor import colored
from yt_dlp.utils import DownloadError


class YoutubeDownloader:
    def __init__(self, video_dir_path: str, audio_dir_path: str, merged_dir_path: str):
        self.video_dir_path = video_dir_path
        self.audio_dir_path = audio_dir_path
        self.merged_dir_path = merged_dir_path
        self.download_queue = []

        for path in [self.video_dir_path, self.audio_dir_path, self.merged_dir_path]:
            os.makedirs(path, exist_ok=True)

    def get_urls(self, urls: str) -> list[str]:
        """Parses newline-separated URLs, expanding playlist links."""
        lines = [line.strip() for line in urls.split("\n") if line.strip() and not line.startswith("#")]
        results = []
        for url in lines:
            if "playlist" in url:
                results.extend(self.get_playlist_urls(url))
            else:
                results.append(url)
        return results

    def get_playlist_urls(self, playlist_url: str) -> list[str]:
        """Extracts video URLs from a playlist."""
        opts = {"extract_flat": True, "quiet": True, "no_warnings": True}
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(playlist_url, download=False)
            entries = info.get("entries") or []
            urls = []
            for entry in entries:
                if not entry:
                    continue
                entry_url = entry.get("url")
                if entry_url and entry_url.startswith("http"):
                    urls.append(entry_url)
                elif entry.get("id"):
                    urls.append(f"https://www.youtube.com/watch?v={entry['id']}")
            return urls
        except Exception as e:
            print(colored(f"Error fetching playlist {playlist_url}: {e}", "red"))
            return []

    def get_urls_from_textFile(self, path: str) -> list[str]:
        """Reads and parses URLs from a text file."""
        with open(path, "r") as file:
            return self.get_urls(file.read())

    def get_videos(self) -> list[str]:
        """Lists downloaded MP4 files in the merged directory."""
        return [f for f in os.listdir(self.merged_dir_path) if f.endswith(".mp4")]

    def choose_resolution(self, formats: list[dict]) -> dict | None:
        """Prompts the user to select a video resolution from available formats."""
        video_formats = [
            f for f in formats
            if f.get("vcodec") not in (None, "none") and f.get("height")
        ]
        video_formats.sort(
            key=lambda f: (
                f["height"],
                f.get("ext") == "mp4",
                f.get("filesize") or f.get("filesize_approx") or 0,
            ),
            reverse=True,
        )

        options = []
        seen = set()
        for f in video_formats:
            res = f"{f['height']}p"
            is_prog = f.get("acodec") not in (None, "none")
            kind = "progressive" if is_prog else "video-only"
            if (res, kind) in seen:
                continue
            seen.add((res, kind))
            size = f.get("filesize") or f.get("filesize_approx")
            size_str = f"~{size / (1024 * 1024):.2f} MB" if size else "size unknown"
            options.append({
                "format_id": f["format_id"],
                "resolution": res,
                "is_progressive": is_prog,
            })
            print(f"{len(options)}) {res} ({kind}) ({size_str})")

        if not options:
            print(colored("No valid resolutions found.", "red"))
            return None

        try:
            choice = int(input("Choose resolution (number): "))
            if 1 <= choice <= len(options):
                return options[choice - 1]
            print(colored("Invalid choice.", "red"))
        except ValueError:
            print(colored("Invalid input.", "red"))
        return None

    def edit_queue_resolutions(self):
        """Edits selected resolutions for items currently in the queue."""
        if not self.download_queue:
            print(colored("Download queue is empty. Nothing to edit.", "yellow"))
            return

        print(colored("\nCurrent Download Queue:", "cyan"))
        for i, item in enumerate(self.download_queue):
            status = "Progressive" if item["is_progressive"] else "Separated"
            print(f"{i + 1}) {item['filename']} - Resolution: {item['resolution']} ({status})")

        while True:
            index_input = input("\nEnter video number to edit resolution (or 'q' to quit): ")
            if index_input.lower() == "q":
                break
            try:
                index = int(index_input) - 1
                if not 0 <= index < len(self.download_queue):
                    print(colored("Invalid number.", "red"))
                    continue
                item = self.download_queue[index]
                print(f"\n{colored('Available resolutions for:', 'yellow')} {item['filename']}")
                new_fmt = self.choose_resolution(item["formats"])
                if new_fmt:
                    item.update(new_fmt)
                    print(colored(f"Resolution updated for '{item['filename']}' to {new_fmt['resolution']}.", "green"))
                else:
                    print(colored(f"Resolution was not changed for '{item['filename']}'.", "yellow"))
            except ValueError:
                print(colored("Invalid input. Please enter a number or 'q'.", "red"))

    def _extract_video_id(self, url: str) -> str | None:
        """Extracts an 11-character YouTube video ID from a URL."""
        pattern = r"(?:https?://)?(?:www\.)?(?:youtube\.com/(?:embed|v|watch\?.*v=|shorts/)|youtu\.be/)([a-zA-Z0-9_-]{11})"
        match = re.search(pattern, url)
        return match.group(1) if match else None

    def build_queue(self, urls: list[str]) -> list[dict]:
        """Builds or updates the download queue from a list of URLs."""
        if self.download_queue:
            print(colored("Download queue already exists.", "yellow"))
            print(f"Current queue has {len(self.download_queue)} items.")
            choice = input(
                "Queue is not empty. Clear it and start fresh (c),\n"
                "Add new URLs to existing queue (a),\n"
                "or Edit existing resolutions (e)?\n(c/a/e): "
            ).lower()

            if choice == "c":
                print("Clearing existing queue...")
                self.download_queue = []
            elif choice == "e":
                self.edit_queue_resolutions()
                return self.download_queue
            elif choice != "a":
                print("Invalid choice. Cancelling build_queue.")
                return self.download_queue

        seen_ids = {item["id"] for item in self.download_queue}
        unique_urls = []
        for url in urls:
            video_id = self._extract_video_id(url)
            if video_id and video_id not in seen_ids:
                seen_ids.add(video_id)
                unique_urls.append((url, video_id))

        if not unique_urls:
            msg = "No new unique URLs provided to add to the existing queue." if self.download_queue else "No valid URLs provided for a new queue."
            print(colored(msg, "yellow"))
            return self.download_queue

        extract_opts = {"quiet": True, "no_warnings": True, "noplaylist": True}
        with yt_dlp.YoutubeDL(extract_opts) as ydl:
            for url, video_id in unique_urls:
                try:
                    info = ydl.extract_info(url, download=False)
                    title = info.get("title") or video_id
                    filename = re.sub(r'[\\/*?:"<>|]', "_", title)

                    print(f"\n{colored('Available resolutions for:', 'yellow')} {filename}")
                    chosen = self.choose_resolution(info.get("formats", []))
                    if not chosen:
                        print(colored("Skipping video due to invalid resolution choice.", "red"))
                        continue

                    self.download_queue.append({
                        "url": url,
                        "id": video_id,
                        "filename": filename,
                        "merged_path": os.path.join(self.merged_dir_path, f"{filename}.mp4"),
                        "formats": info.get("formats", []),
                        **chosen,
                    })
                except (DownloadError, Exception) as e:
                    print(colored(f"Error processing URL {url}: {e}", "red"))

        return self.download_queue

    def download(self):
        """Downloads and merges all queued items into the merged directory."""
        if not self.download_queue:
            print(colored("Download queue is empty. Nothing to download.", "yellow"))
            return

        print(colored(f"\nStarting download for {len(self.download_queue)} items in the queue...", "green"))

        for task in self.download_queue:
            filename = task["filename"]
            if os.path.exists(task["merged_path"]):
                print(f"{filename} already exists in merged folder.")
                continue

            fmt = (
                task["format_id"]
                if task["is_progressive"]
                else f"{task['format_id']}+bestaudio[ext=m4a]/{task['format_id']}+bestaudio"
            )
            safe_name = filename.replace("%", "%%")
            opts = {
                "format": fmt,
                "merge_output_format": "mp4",
                "paths": {
                    "home": self.merged_dir_path,
                    "temp": self.video_dir_path,
                },
                "outtmpl": f"{safe_name}.%(ext)s",
                "noplaylist": True,
                "no_warnings": True,
                "concurrent_fragment_downloads": 8,
            }

            try:
                print(f'{colored("Downloading:", "cyan")} {filename} ({task["resolution"]})')
                with yt_dlp.YoutubeDL(opts) as ydl:
                    ydl.download([task["url"]])
                print(f'{filename} {colored("downloaded ✓", "green")}\n')
            except Exception as e:
                print(f'{task["url"]} / {colored("error", "red")} => {e}')