# Automatic social posting

The workflow `.github/workflows/social-post.yml` posts to the Agritech Awareness LinkedIn, X and Instagram accounts through [Buffer](https://buffer.com). The website is the source of truth.

- **Weekly post**: every Tuesday at 09:00 Lagos time (set in `social/posts.json`). Weeks with a carousel post it as **one post**: all 5 slides as an Instagram carousel, a swipeable PDF document on LinkedIn (`social/carousel/wkNN.pdf`), and slides 1 to 4 on X (X allows 4 images). Other weeks post the flyer. Images are in `social/`.
- **Video sessions**: a recording is posted only once it is on the website, that is, once `data.json` gives the week a recording (`res.rec.file` pointing to a file in `video/`, or `res.rec.url`). Pushing that change to `main` starts the workflow, which posts:
  - LinkedIn: the whole video.
  - Instagram: the whole video, as a Reel.
  - X: the first 2 min 20 s (X's limit for standard accounts) and a link to the full session on the site.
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
