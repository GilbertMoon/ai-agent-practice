import ReactMarkdown, { defaultUrlTransform } from "react-markdown";
import remarkGfm from "remark-gfm";

/**
 * 안전한 Markdown 렌더링.
 * - react-markdown은 원시 HTML을 DOM으로 만들지 않는다(rehype-raw 미사용). <script> 등은 텍스트로 남거나 제거된다.
 * - URL은 http(s)/mailto/상대 경로만 허용한다. javascript:, data: 등은 빈 링크가 된다.
 * - 외부 링크는 새 탭 + noopener noreferrer.
 * 보고서 본문은 LLM 생성물(비신뢰 입력)이므로 이 컴포넌트로만 렌더링한다.
 */
const SAFE = /^(https?:|mailto:|#|\/(?!\/))/i;

export function safeUrl(url: string): string {
  const t = defaultUrlTransform(url);
  return t && SAFE.test(t) ? t : "";
}

export function Markdown({ text }: { text: string }) {
  return (
    <div className="markdown">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        skipHtml
        urlTransform={safeUrl}
        components={{
          a: ({ href, children }) =>
            href ? (
              <a href={href} target="_blank" rel="noopener noreferrer">
                {children}
              </a>
            ) : (
              <span>{children}</span>
            ),
          img: ({ alt }) => <span className="muted">[이미지: {alt ?? "생략"}]</span>,
        }}
      >
        {text}
      </ReactMarkdown>
    </div>
  );
}
