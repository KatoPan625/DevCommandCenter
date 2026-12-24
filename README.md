# Dev Command Center

Xem trạng thái git, GitHub, Vercel, Docker và máy của mọi dự án trên một trang chạy ngay trên máy bạn, thay vì mở từng thư mục và từng trang web.

[![Python + FastAPI](https://img.shields.io/badge/Python-FastAPI-3178c6?style=flat)](requirements.txt)
![Platform: Windows](https://img.shields.io/badge/platform-Windows-555?style=flat)
![License: TODO](https://img.shields.io/badge/license-TODO-lightgrey?style=flat)

[Đặc tả thiết kế](docs/BRIEF-v2.md)

`[TODO: thêm ảnh chụp hoặc GIF 10 giây tại docs/demo.gif, che tên dự án riêng tư]`

## Kiến trúc

Một tiến trình Python phục vụ cả trang web lẫn API, chỉ nghe trên `127.0.0.1`. Ứng dụng không có database: trạng thái được đọc trực tiếp từ các công cụ dòng lệnh đã cài trên máy.

```mermaid
flowchart TB
  page["Trang web<br/>HTML, CSS, JS thuần"]

  subgraph server["FastAPI trên 127.0.0.1:8765"]
    guard["Kiểm tra Host<br/>và token"]
    repos["Quét repo<br/>8 luồng"]
    ext["GitHub, Vercel<br/>cache 3 phút"]
    sys["System, ports<br/>psutil"]
    ctl["Docker, script<br/>trong config"]
    meta["Ghim, tag,<br/>ghi chú, TODO"]
  end

  run["util.run<br/>không shell, có timeout"]
  cli["git, gh, vercel,<br/>docker"]
  file[("data/meta.json")]

  page -- "X-DCC-Token" --> guard
  guard --> repos --> run
  guard --> ext --> run
  guard --> ctl --> run
  guard --> sys
  guard --> meta --> file
  run --> cli
```

1. Khi khởi động, server tạo một token ngẫu nhiên và chèn vào trang. Trang gửi lại token này trong mọi lệnh gọi `/api/*`.
2. Middleware từ chối `Host` lạ trước, rồi đến token sai. Sau đó request mới tới route.
3. [`gitrepos.py`](app/gitrepos.py) quét các thư mục trong `scan_roots`, đọc trạng thái từng repo và rút ra `owner/repo` từ remote.
4. [`github.py`](app/github.py) và [`vercel_ctl.py`](app/vercel_ctl.py) dùng lại danh sách đó để hỏi PR, issue, CI và deploy. Một repo lỗi không làm mất dữ liệu của repo khác.
5. Trang tự hỏi lại theo chu kỳ riêng của từng loại dữ liệu và dừng khi tab bị ẩn.

## Quyết định kỹ thuật và đánh đổi

| Quyết định | Lựa chọn | Lý do và đánh đổi |
|---|---|---|
| Nguồn dữ liệu | Gọi `git`, `gh`, `vercel`, `docker` thay vì API của từng dịch vụ | Dùng lại phiên đăng nhập có sẵn, ứng dụng không giữ token của dịch vụ nào. Mỗi lần đọc tốn thêm tiến trình con. |
| Chống trang web lạ | Chỉ nghe loopback, kiểm tra `Host`, token mới mỗi lần chạy, không CORS | Một trang web khác không gọi được API. Đổi lại, phải tải lại trang sau khi khởi động lại server. |
| Repo không đáng tin hoàn toàn | Gọi git với fsmonitor, hook, filter, `core.sshCommand` và credential helper bị vô hiệu | Xem trạng thái không chạy lệnh cài sẵn trong repo. **Fetch all** vì thế có thể lỗi với repo riêng tư qua HTTPS. |
| Chạy lệnh | Chỉ script khai báo trong config, lệnh dạng mảng, không qua shell | Trình duyệt chỉ gửi `id`, không gửi được lệnh. Thêm script phải sửa file và khởi động lại. |
| Lưu trữ | Một file JSON, ghi vào file tạm rồi thay thế | Dễ sao lưu và sửa tay. File hỏng được giữ lại dưới tên `.bad-<thời gian>`. Không hợp cho nhiều người dùng. |

## Công nghệ và cấu trúc

| Lớp | Công nghệ và vai trò |
|---|---|
| Backend | Python, FastAPI, Uvicorn |
| Số liệu máy | psutil: CPU, RAM, ổ đĩa, port |
| Frontend | HTML, CSS, JavaScript thuần, không cần build |
| Tích hợp | Git, GitHub CLI, Vercel CLI, Docker CLI |
| Kiểm tra | pytest, mọi lệnh ngoài đều được giả lập |

```text
.
├── app/
│   ├── main.py          Route, kiểm tra Host và token
│   ├── config.py        Đọc và kiểm tra config.json
│   ├── util.py          Hàm chạy tiến trình con dùng chung
│   ├── gitrepos.py      Quét repo, trạng thái, fetch
│   ├── projects.py      Nhận diện loại dự án
│   ├── github.py        PR, issue, CI
│   ├── vercel_ctl.py    Ba lần deploy gần nhất
│   ├── docker_ctl.py    Container và log
│   ├── system.py        CPU, RAM, ổ đĩa, port
│   ├── scripts.py       Chạy script trong config
│   └── meta.py          Ghim, tag, link, ghi chú, TODO
├── static/              Giao diện
├── tests/               pytest
├── docs/                Đặc tả thiết kế
└── config.example.json  Cấu hình mẫu
```

## Chạy trên máy

Cần Windows 10/11, Python 3.11 trở lên (khuyên 3.13) và Git. Linux và macOS chưa được thử; nút **Explorer** chỉ chạy trên Windows.

```powershell
git clone https://github.com/KatoPan625/DevCommandCenter.git
cd DevCommandCenter
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item config.example.json config.json
```

Sửa `scan_roots` trong `config.json` thành thư mục chứa dự án của bạn, rồi:

```powershell
.\.venv\Scripts\python.exe -m app.main
```

Mở http://127.0.0.1:8765. Nhấn `Ctrl+C` để tắt.

<details>
<summary>Công cụ không bắt buộc</summary>

Thiếu công cụ nào thì phần đó hiện "unavailable", các phần khác vẫn chạy.

| Công cụ | Dùng cho | Chuẩn bị |
|---|---|---|
| GitHub CLI | PR, issue, CI | `gh auth login`; repo có remote `origin` trên github.com |
| Vercel CLI | Trạng thái deploy | `vercel login`; repo đã chạy `vercel link` |
| Docker Desktop | Container trong tab System | Docker đang chạy |
| VS Code | Nút **VS Code** | Lệnh `code` có trong `PATH` |

</details>

<details>
<summary>Cấu hình (config.json)</summary>

Ứng dụng không dùng biến môi trường. Không có `config.json` thì nó đọc `config.example.json`. Cấu hình sai thì ứng dụng dừng và báo lỗi bắt đầu bằng `config:`.

| Khóa | Bắt buộc | Mặc định | Mô tả |
|---|---|---|---|
| `port` | Không | `8765` | Cổng web; host luôn là `127.0.0.1` |
| `scan_roots` | Có | `[]` | Thư mục để tìm repo. Trong JSON, mỗi dấu `\` viết thành `\\` |
| `scan_depth` | Không | `2` | Số cấp thư mục con được quét |
| `git_timeout`, `fetch_timeout`, `docker_timeout` | Không | `15`, `60`, `30` | Thời gian chờ, tính bằng giây |
| `scripts` | Không | `[]` | Script hiện trong tab System |

Mỗi script có `id` duy nhất, `name`, `cmd` dạng mảng, `cwd` (mặc định `.`) và `timeout` (mặc định 60 giây):

```json
{"id": "docmind-test", "name": "DocMind tests", "cmd": ["npm", "test"], "cwd": "D:\\Projects\\DocMind", "timeout": 300}
```

Script chạy với quyền của bạn. Chỉ thêm lệnh bạn tin tưởng.

</details>

<details>
<summary>Cách dùng</summary>

**Tab Projects**

| Thao tác | Cách làm |
|---|---|
| Tìm hoặc lọc dự án | Ô **Search projects**, ô **Only dirty**, các chip tag |
| Ghim dự án lên đầu | Bấm **☆** trên thẻ |
| Thêm tag, link, ghi chú, TODO | **Edit**, rồi **Save** |
| Xem PR, issue, deploy | **Details** |
| Mở thư mục | **VS Code** hoặc **Explorer** |
| Cập nhật ahead/behind | **Fetch all** |
| Bỏ qua cache GitHub và Vercel | **Refresh GitHub/Vercel** |

Trên thẻ, `↑1 ↓2` nghĩa là đi trước remote 1 commit và đi sau 2 commit; `no upstream` là branch chưa theo dõi remote nào.

**Tab System:** CPU, RAM, ổ đĩa; Start, Stop, Restart và Logs cho container; các port đang nghe; nút **Run** cho script.

**Chu kỳ cập nhật:** CPU và RAM 3 giây, Docker và port 10 giây, repo 30 giây, GitHub và Vercel 3 phút.

Ghi chú và ghim nằm trong `data/meta.json`, không được commit. Hãy tự sao lưu nếu bạn ghi nhiều.

</details>

<details>
<summary>Xử lý sự cố</summary>

| Triệu chứng | Cách xử lý |
|---|---|
| "Server restarted, reload page" | Nhấn F5 để nhận token mới |
| `[Errno 10048]` khi khởi động | Cổng đang bị chiếm. Đổi `port` hoặc tắt server cũ |
| Không thấy dự án | Kiểm tra `scan_roots` và tăng `scan_depth` |
| `dubious ownership` | Nếu repo là của bạn, chạy `git config --global --add safe.directory "<đường dẫn>"` |
| "gh not authenticated" | Chạy `gh auth login` |
| GitHub hoặc Vercel "unavailable" | Cài CLI, kiểm tra `PATH`, rồi khởi động lại server |
| Nút VS Code báo lỗi | Kiểm tra lệnh `code`. Đường dẫn chứa một trong các ký tự `"%&\|<>^!` bị từ chối |

</details>

## API

API chỉ dành cho trang web đi kèm. Mọi đường dẫn cần header `X-DCC-Token`.

| Đường dẫn | Mục đích | Tham số chính |
|---|---|---|
| `GET /api/repos` | Quét và đọc trạng thái repo | |
| `POST /api/repos/fetch` | `git fetch` mọi repo rồi đọc lại | |
| `GET /api/github`, `GET /api/vercel` | PR, issue, CI; deploy | `refresh=1` để bỏ qua cache |
| `GET /api/meta`, `PUT /api/meta/{key}` | Đọc, lưu ghi chú của dự án | `pinned`, `tags`, `links`, `note`, `todos` |
| `POST /api/open` | Mở repo bằng VS Code hoặc Explorer | `path`, `app` |
| `GET /api/system`, `GET /api/ports` | Số liệu máy, port đang nghe | |
| `GET /api/docker`, `GET /api/docker/{id}/logs` | Container, log | `tail`, tối đa 2000 |
| `POST /api/docker/{id}/{action}` | `start`, `stop`, `restart` | |
| `GET /api/scripts`, `POST /api/scripts/{id}/run` | Liệt kê, chạy script | |

<details>
<summary>Ví dụ: đọc trạng thái repo</summary>

Token nằm trong thẻ `meta` của trang:

```powershell
$html = (Invoke-WebRequest http://127.0.0.1:8765/).Content
$token = [regex]::Match($html, 'name="dcc-token" content="([^"]+)"').Groups[1].Value
Invoke-RestMethod http://127.0.0.1:8765/api/repos -Headers @{ 'X-DCC-Token' = $token } | ConvertTo-Json -Depth 4
```

Một phần tử trong kết quả, với giá trị minh họa:

```json
{
  "name": "docsheet",
  "path": "D:\\Projects\\docsheet",
  "branch": "main",
  "dirty": true,
  "changed": 2,
  "ahead": 1,
  "behind": 0,
  "last_commit": { "hash": "3487135", "subject": "Update README", "date": "2026-12-20T09:12:00+07:00" },
  "project_type": "node",
  "has_venv": false,
  "has_node_modules": true,
  "error": null,
  "key": "9f2c4e1ab07d3358",
  "github": "KatoPan625/docsheet",
  "vercel_linked": true
}
```

</details>

## Kiểm tra, giới hạn và giấy phép

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Test không gọi git, gh, vercel hay docker thật.

Giới hạn đã biết:

- Git vẫn đọc các cấu hình khác của repo, nên chỉ để trong `scan_roots` những thư mục bạn sẵn sàng tự mở.
- Mọi chương trình chạy trên máy bạn đều đọc được trang và lấy được token. Token chỉ chặn trang web lạ, không chặn phần mềm trên máy.
- Danh sách PR và issue lấy tối đa 20 mục mỗi repo; CI chỉ hiện lần chạy gần nhất.

Lộ trình: `[TODO: ghi các mốc tiếp theo, nếu có]`

Giấy phép: `[TODO: chọn giấy phép và thêm file LICENSE]`. Khi chưa có giấy phép, mã nguồn được giữ mọi quyền theo mặc định.
