# Master of Movie

The project has two separate websites (Customer and Admin) that share one API and database. Each site has separate HTML pages and shares its stylesheet and JavaScript to keep the design and features consistent.

## Customer pages

- Movies: `http://127.0.0.1:8000/frontend/movies.html`
- Sign in: `http://127.0.0.1:8000/frontend/login.html`
- Dashboard: `http://127.0.0.1:8000/frontend/dashboard.html`
- My bookings: `http://127.0.0.1:8000/frontend/bookings.html`
- Book a movie: `http://127.0.0.1:8000/frontend/booking.html`
- Support: `http://127.0.0.1:8000/frontend/support.html`

## Admin pages

- Sign in: `http://127.0.0.1:8000/admin/login.html`
- Dashboard, movies, bookings, messages and online customers are separate pages under `/admin/`.
- API: `http://127.0.0.1:8000/api/`

Customers can register, browse and filter movies by genre, make bookings, review their orders and contact support. Admins can publish single movies or series, select multiple genres or add a custom genre, review bookings, answer messages and see online customers. Runtime is required for single movies and omitted for series. Uploaded MP4 trailers are prepared for progressive browser playback without re-encoding their audio or video; existing uploaded MP4 trailers are optimized when the API starts. For smooth browser decoding, H.264/AAC MP4 at 720p and 24–30 fps is recommended. If frames still stutter, enable hardware acceleration in the browser or upload a lower-resolution encode. Uploaded posters and trailers are saved outside the workspace by default and remain available until their movie is deleted. The upload limit is 50 MB per file.

## Running locally

When this folder is opened as a VS Code workspace, the `Open Master of Movie` task starts the API if needed and opens the Customer site automatically. The first time, allow automatic tasks if VS Code asks. The API also serves both websites, so Live Server is not required.

Open the Admin site at `http://127.0.0.1:8000/admin/login.html`. The API reads `MOVIE_ADMIN_PASSWORD` from its environment, or a local password file at `~/.config/master-of-movie/admin-password` when that variable is not set. Keep this local file private and do not add it to the project. To start the API manually outside VS Code, run:

```bash
MOVIE_ADMIN_PASSWORD='your-admin-password' python3 server/app.py
```

The Customer site is at `http://127.0.0.1:8000/frontend/movies.html`. Opening an HTML file directly with a `file://` URL does not start the API or a web server; open the local HTTP address instead.

The SQLite database and uploaded files are stored in `~/.local/share/master-of-movie/` by default (or `$XDG_DATA_HOME/master-of-movie/`). On first startup, existing `server/movies.sqlite3` and `server/uploads/` are copied there without replacing existing user data. Set `MOVIE_DB_PATH` and/or `MOVIE_UPLOAD_DIR` to use custom locations.

To host the sites separately, deploy `frontend/` as the Customer site and `admin/` as the Admin site. Set `movie-api-url` on each page to the API URL and set `movie-customer-url` on Admin pages to the Customer URL. Add both website origins to `MOVIE_ALLOWED_ORIGINS`, separated by commas. The API listens on `127.0.0.1` by default; for external hosting, use `MOVIE_API_HOST=0.0.0.0` behind an HTTPS reverse proxy. Keep the Admin password in the server environment.

The support bot answers common questions about bookings, prices and movies. Messages are saved for Admin replies. Bookings do not yet include payments.
