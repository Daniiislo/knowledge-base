# Mốc 1: GitHub marketplace cho Codex và Claude Code

> Bản tiếng Việt để đọc và góp ý. [Bản tiếng Anh là tài liệu chuẩn](2026-12-15-m1-github-marketplace-design.md).

**Trạng thái:** Đã thống nhất định hướng; chưa cho phép triển khai.  
**Tài liệu liên quan:** [Product Spec](../PRODUCT_DESIGN.vi.md) · [Roadmap](../ROADMAP.md) · [Plan triển khai](../plans/2026-12-15-m1-github-marketplace.vi.md)

## Kết quả cần đạt

Người duy trì thêm catalog `knowledge-base` từ GitHub private, cài `kb` và chủ động gọi skill `about` đã cài trong dự án kiểm thử đã được duyệt trên cả hai host. Kiểm thử Codex CLI trước. Claude Code kiểm thử sau, khi có CLI chạy được và tài khoản được phép dùng. Đây là **một mốc với hai kết quả kiểm thử riêng**.

## Cách làm và cấu trúc gói

Một repo phân phối private `<github-owner>/knowledge-base` chứa cả hai định dạng catalog. Mỗi host đọc metadata theo chuẩn riêng; nội dung skill nằm trong một `SKILL.md` dùng chung. Không cần nhân bản skill, tạo repo phân phối thứ hai hay viết lớp bọc chung. Load từ đĩa có ích khi debug nhưng bỏ qua đường cài từ GitHub, nên không đủ để nghiệm thu.

| Mục | Codex CLI | Claude Code |
| --- | --- | --- |
| File catalog (tên `knowledge-base`) | `.agents/plugins/marketplace.json` | `.claude-plugin/marketplace.json` |
| Mã plugin khi cài | `kb@knowledge-base` | `kb@knowledge-base` |
| Manifest (phiên bản đầu `0.1.0`) | `plugins/kb/.codex-plugin/plugin.json` | `plugins/kb/.claude-plugin/plugin.json` |
| Đường dẫn gói tính từ gốc catalog | `./plugins/kb` | `./plugins/kb` |
| Cách gọi chủ động | Chọn skill đã cài qua trình chọn skill của Codex, ghi lại selector thực tế | `/kb:about` |

File dùng chung là `plugins/kb/skills/about/SKILL.md`. Skill phải giới thiệu **Knowledge Base (kb)** và nói rõ bản này chưa tạo KB. Skill không được đọc file dự án, chạy lệnh, ghi file, gọi công cụ khác hay chuyển nội dung dự án. Chỉ gọi chủ động: dùng `disable-model-invocation` trong frontmatter cho Claude và cấu hình chính sách Codex trong `skills/about/agents/openai.yaml`. Phải xác minh cả hai host đọc đúng file dùng chung; câu trả lời nghe giống không đủ làm bằng chứng.

## Dự án đích và quyền hạn

- Dùng một dự án kiểm thử riêng đã được duyệt, chỉ để cài và gọi skill. Nếu có thể, dùng cùng dự án cho cả hai host. Không quét repo hay sửa source; cần phê duyệt riêng nếu muốn dùng dự án đó cho mốc 2.
- Chỉ giữ bản cài đã xác minh nếu được phép. Claude Code cài ở scope local của dự án kiểm thử đã được duyệt. Với Codex, kiểm tra phạm vi trước vì không được mặc định lệnh cài chỉ ảnh hưởng project hiện tại. Nếu có thể bật ngoài dự án kiểm thử đã được duyệt, đề xuất profile Codex riêng hoặc xin duyệt phạm vi rộng hơn. Không tự đổi cấu hình chung/cấu hình project đang được Git theo dõi, cấp trust hay giảm hạn chế đang có. Dừng trước khi gọi nếu phiên có thể đưa nội dung dự án ra ngoài phạm vi đã đồng ý.
- Dùng thông tin xác thực Git đã được cấp quyền đọc repo private. Không lưu hoặc in thông tin xác thực, không đổi visibility hay cài đặt GitHub. Thiết lập tài khoản, cài plugin, commit và push vẫn là các bước xin phép riêng theo [quy tắc làm việc](../../AGENTS.md).

## Tiêu chí nghiệm thu

| Mã | Bằng chứng đạt |
| --- | --- |
| P: đóng gói | Hai catalog trỏ đúng một mục `kb` tới `./plugins/kb`. Kiểm tra hai manifest khớp tên/phiên bản, đúng skill dùng chung, cấu hình gọi thủ công và đúng tập file cho phép. Không quét source hay gọi công cụ. |
| C: Codex đầu-cuối | Thêm catalog được cấp quyền từ GitHub rồi cài thành công. Phiên Codex CLI mới trong dự án kiểm thử đã được duyệt chọn đúng skill `about` đã cài và trả về nội dung đã thống nhất. Ghi phiên bản host, revision, selector thực tế và scope của bản giữ lại. |
| A: Claude Code đầu-cuối | Khi tài khoản và CLI sẵn sàng, thêm marketplace riêng trong Claude Code, cài scope local ở dự án kiểm thử đã được duyệt, rồi gọi `/kb:about` trong phiên mới. Ghi phiên bản, revision, kết quả và scope bản giữ lại. |

Mốc 1 chỉ xong khi P, C và A đều đạt. Báo riêng tình trạng mỗi host: **chưa chạy**, **đang bị chặn**, **không đạt** hoặc **đạt**. Nếu Codex đạt trước trong khi Claude Code chưa sẵn sàng, báo đúng trạng thái đó, không gọi là «tương thích cả hai». Nếu gói thay đổi sau khi một host đã pass, chạy lại bài test bị ảnh hưởng trên revision mới trước khi kết luận tương đương.

## Ngoài phạm vi

Không làm `init`, danh sách file, scanner, source map, ingest, curator, hook, MCP server, script đóng gói trong plugin, dependency bổ sung, registry ngoài marketplace private, đổi visibility, phát hành GitHub hay CI. Không tự động lấy quyền truy cập dữ liệu khách hàng hoặc project không liên quan.

## Tài liệu chính thức

- OpenAI: [đóng gói plugin và định nghĩa marketplace](https://developers.openai.com/plugins/build/plugins), [tạo skill](https://learn.chatgpt.com/docs/build-skills).
- Anthropic: [tạo marketplace](https://code.claude.com/docs/en/plugins/create-marketplace), [tạo plugin](https://code.claude.com/docs/en/plugins/create), [cài và quản lý plugin](https://code.claude.com/docs/en/plugins/install).
