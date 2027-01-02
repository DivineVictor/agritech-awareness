# Automatic social posting

The workflow `.github/workflows/social-post.yml` posts to the Agritech Awareness LinkedIn, X and Instagram accounts through [Buffer](https://buffer.com). The website is the source of truth.

- **Weekly post**: every Tuesday at 09:00 Lagos time (set in `social/posts.json`). Weeks with a carousel post it as **one post**: all 5 slides as an Instagram carousel, a swipeable PDF document on LinkedIn (`social/carousel/wkNN.pdf`), and slides 1 to 4 on X (X allows 4 images). Other weeks post the flyer. Images are in `social/`.
- **Video weeks**: the full-length video lives on the website (`data.json` `res.rec.file`). Social media gets a **short version of 10 to 15 minutes**: save it as `video/wkNN-social.mp4` (or name it in `res.rec.social`). Once it is pushed to `main`, the workflow posts it:
  - LinkedIn and Instagram: the short version. (Instagram shows every video post as a Reel; that is only its name for a video post.)
  - X: the first 2 min 20 s of the short version (X's limit for standard accounts) and a link to the full session on the site.
  - With no short version, the website video is posted only if it is 15 minutes or less (Instagram's limit). A longer one waits for the short version.
  - For a hosted link (`rec.url`, such as YouTube), the flyer image goes out with the link instead.
- A recording never goes out before its own flyer, and every post is logged in `social/posted.json`, so nothing is posted twice.
- Keep each video file under 100 MB (GitHub's limit; 720p is plenty).

## One-time setup

1. Connect the LinkedIn Page, X account and Instagram Professional account in Buffer.
2. In Buffer (publish.buffer.com), open Settings and create an API key.
3. In this repository: Settings > Secrets and variables > Actions > New repository secret, name `BUFFER_API_KEY`, value the key.
4. Actions > Post to social media > Run workflow, mode `check`. The log lists the three channels Buffer found.
5. Run it again with mode `dry-run` and week `1` to read exactly what would be posted.
6. To switch on automatic posting: Settings > Secrets and variables > Actions > Variables > New repository variable, name `POSTING_ENABLED`, value `true`. Until then, scheduled runs only print what they would post.

To pause posting, set `POSTING_ENABLED` to `false`. To post one week by hand, run the workflow with mode `live` and that week's number.

## One-off posts

`social/posts.json` → `extras` holds posts outside the weekly plan. Each is handed to Buffer on its date (by the 09:00 run) and goes out at its own time. Now: the vision video on Tuesday 5 January 2027 at 12:00 Lagos time on all three (LinkedIn and X: `video/vision-v2.mp4`, 2 min 8 s, under X's 2 min 20 s; Instagram: `social/vision-reel.mp4`, the same video in a 9:16 frame for Reels).

## Friday X threads (for the LinkedIn articles)

`social/threads.json` holds one entry per article: date, time (Lagos), the thread's posts (each under 280 characters), the cover image for post 1 and an optional `link`. **Only entries with `"approved": true` are posted.** On its Friday the 09:00 run hands the thread to Buffer, which publishes it at its time as one connected thread (each post replies to the one before). The LinkedIn article itself is pasted onto the Page by hand.
