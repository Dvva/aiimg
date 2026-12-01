## 渲染测试：Mermaid + 图片

先看一张本地图片：

![测试图片](test_image.png)

下面是一个 Mermaid 流程图：

```mermaid
flowchart LR
    A[Markdown] --> B{是否包含 Mermaid}
    B -->|是| C[浏览器渲染]
    B -->|否| D[直接排版]
```

还有一个时序图：

```mermaid
sequenceDiagram
    用户->>AI: 提问
    AI-->>用户: 回答
```
