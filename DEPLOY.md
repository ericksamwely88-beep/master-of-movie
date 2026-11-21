# Deploy Master of Movie to GitHub + Render

This guide covers pushing the project to GitHub and deploying on Render as a single web service that serves the API, customer site, admin site, and shared assets.

## 1. Push to GitHub

From the project root (`/home/pc/project/web`):

```bash
git init
git add .
git commit -m "Initial commit: Master of Movie with YouTube/Cloudinary trailer support"
git branch -M main
git remote add origin https://github.com/YOUR_USERNAME/master-of-movie.git
git push -u origin main
```

The `.gitignore` excludes the local SQLite database, uploads, `__pycache__`, `.env`, and `render.yaml` so they are not committed.

## 2. Create the Render Web Service

1. Log in to [Render](https://render.com).
2. Click **New + → Web Service**.
3. Connect your GitHub repository and select `master-of-movie`.
4. Configure:

| Setting | Value |
|---------|-------|
| Runtime | Python 3 |
| Build Command | `pip install -r requirements.txt` |
| Start Command | `python3 server/app.py` |
| Plan | Free (or paid for persistent disk) |

## 3. Environment Variables (Render Dashboard)

Add these under **Environment** in the Render service:

| Variable | Value | Notes |
|----------|-------|-------|
| `PORT` | `10000` | Render assigns the port; the app reads `PORT` first |
| `MOVIE_ADMIN_PASSWORD` | `your-secure-password` | Required for admin login |
| `MOVIE_ALLOWED_ORIGINS` | `https://your-app.onrender.com,https://your-custom-domain.com` | Comma-separated; include your Render URL and any custom domain |
| `MOVIE_API_HOST` | `0.0.0.0` | Required for Render to accept external traffic |

> Render sets `PORT` automatically. The app uses `os.environ.get("PORT", ...)` so it listens on Render's assigned port.

## 4. Database & File Storage on Render

- **Database:** The app stores SQLite at `~/.local/share/master-of-movie/movies.sqlite3` by default (outside the workspace). On Render's free tier, the disk is ephemeral — data resets on each deploy. For persistent data, attach a Render **Persistent Disk** mounted at `/var/data` and set `MOVIE_DB_PATH=/var/data/master-of-movie/movies.sqlite3`.
- **Trailers:** Trailers are now stored as **YouTube or Cloudinary URLs**, not uploaded files. No video files are stored on Render's disk.
- **Posters:** Poster image uploads still go to `~/.local/share/master-of-movie/uploads/`. With a persistent disk, set `MOVIE_UPLOAD_DIR=/var/data/master-of-movie/uploads`.

## 5. CORS

The admin and customer sites call the API from the browser. `MOVIE_ALLOWED_ORIGINS` must include your Render app URL (e.g. `https://master-of-movie.onrender.com`) so browsers allow cross-origin requests.

If you deploy the frontend/admin separately, add both origins separated by commas.

## 6. Verify

After deploy, open:
- Customer: `https://your-app.onrender.com/frontend/movies.html`
- Admin: `https://your-app.onrender.com/admin/login.html`
- API: `https://your-app.onrender.com/api/`

## 7. Trailer Workflow (Admin)

In **Admin → Movies → Add a movie**:

- Paste a **YouTube** link: `https://www.youtube.com/watch?v=VIDEO_ID`, `https://youtu.be/VIDEO_ID`, or `https://www.youtube.com/embed/VIDEO_ID`
- Or paste a **Cloudinary video** URL: `https://res.cloudinary.com/.../video/upload/...mp4`
- The trailer file upload is now optional — you can skip it entirely.

The backend converts YouTube links to embed format (`https://www.youtube.com/embed/VIDEO_ID`) automatically.

## 8. Trailer Playback (Customer)

When a customer clicks **Trailer** on a movie card:

- **YouTube:** Plays in an embedded `<iframe>` inside the trailer modal.
- **Cloudinary / MP4:** Plays in an HTML5 `<video>` element.
- **No trailer:** Shows a friendly message that no trailer is available.