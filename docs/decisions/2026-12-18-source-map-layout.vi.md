# Cấu trúc thư mục source map

Trạng thái: đã duyệt. [Bản tiếng Anh](2026-12-18-source-map-layout.md) là bản chuẩn.

Giữ nguyên CLI và JSON. Từ `tools/source_map/__main__.py` đi đến
`pipeline/build.py`: Git chọn file theo phạm vi, catalog chọn adapter,
adapter tạo dữ kiện, assembler gán ID và nối cạnh, resolver chạy sau cùng
nếu cần dữ kiện đã gom. C# độc lập vẫn dùng Roslyn theo nhóm file, không
fallback về bộ đọc khác.

## Luồng dựng graph từ đầu đến cuối

Ngoài runner của skill, các đường dẫn dưới đây tính từ `tools/source_map/`.

```text
kb:init (bản thử) → plugins/kb/skills/init/run.py → __main__.py (build)
                                                         |
                                                pipeline/build.py
                                                         |
                                               pipeline/inventory.py
                                            Git chọn file được phép đọc
                                                         |
                    +------------------------------------+------------------------------------+
                    |                                                                         |
                 C# (.cs)                                                       Định dạng khác được hỗ trợ
             pipeline/batch.py                                           pipeline/read.py → adapters/catalog.py
    adapters/dotnet/csharp/roslyn.py                                      → reader trong adapters/<format>/extract.py
    → compiler/Program.cs (Roslyn)                                         → Tree-sitter nếu reader cần dùng
    trả khai báo và đích lời gọi                                         trả dữ kiện riêng của định dạng
                    |                                                                         |
                    +------------------------------------+------------------------------------+
                                                         |
                                               pipeline/assemble.py
                                           gán ID, tạo node và nối cạnh
                                                         |
                                                pipeline/resolve.py
                                           gọi resolver bổ sung khi cần
                                                         |
                                              __main__.py ghi graph JSON
```

Inventory dùng Git index để chọn đường dẫn, nhưng reader đọc nội dung hiện
tại trên ổ đĩa. Roslyn phân tích các file C# theo nhóm; bước resolver sau đó
không xác định lại đích lời gọi C#. Chạy CLI trực tiếp bắt đầu ở
`__main__.py`; khi chạy qua skill thử nghiệm, đầu ra là `kb-source-map.json`.

## Đăng ký adapter

Đặt reader và resolver của một định dạng cạnh nhau dưới `adapters/`. Gom
chung các định dạng dùng logic chung, như JS/TS hoặc markup .NET. Catalog
là nơi đăng ký tường minh đuôi file, đường dẫn đặc biệt và compiler
profile. Khi mở rộng, thêm adapter, một mục trong catalog và test. Không
sửa inventory hay assembler. Không nạp adapter từ repo đang được phân tích.

Thứ tự: lưu graph và query trước khi sửa, di chuyển module, tách điều phối
và ráp graph mà không đổi thứ tự kết quả, rồi so sánh và chạy regression.
Không thêm định dạng, dependency, lệnh, tính năng theo host hoặc schema
mới. [Quyết định dùng compiler](2026-12-18-source-map-compiler.vi.md) ghi
đối chiếu Graphify: giữ cách tách trích dữ kiện và dựng graph, nhưng gom
adapter KB theo định dạng mà nó xử lý.
