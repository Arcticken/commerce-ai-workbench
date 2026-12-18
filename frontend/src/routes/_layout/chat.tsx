import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"
import { Bot, LoaderCircle, Send, Sparkles, Trash2, User } from "lucide-react"
import { useEffect, useRef, useState } from "react"

import { type ChatMessagePublic, ChatService, KnowledgeService } from "@/client"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { Textarea } from "@/components/ui/textarea"
import useCustomToast from "@/hooks/useCustomToast"
import { handleError } from "@/utils"

const API_URL = import.meta.env.VITE_API_URL ?? ""
const ALL_DOCS = "__all__"

export const Route = createFileRoute("/_layout/chat")({
  component: ChatAssistant,
  head: () => ({
    meta: [{ title: "AI Assistant - FastAPI Template" }],
  }),
})

type StreamEvent =
  | { type: "start" }
  | { type: "delta"; text: string }
  | { type: "error"; message: string }
  | { type: "done" }

async function consumeSseStream(
  response: Response,
  onEvent: (event: StreamEvent) => void,
) {
  const reader = response.body?.getReader()
  if (!reader) throw new Error("服务器未返回可读取的数据流")

  const decoder = new TextDecoder()
  let buffer = ""

  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })

    const frames = buffer.split("\n\n")
    buffer = frames.pop() ?? ""
    for (const frame of frames) {
      const dataLine = frame
        .split("\n")
        .find((line) => line.startsWith("data:"))
      if (!dataLine) continue
      const payload = dataLine.slice("data:".length).trim()
      if (!payload) continue

      let event: StreamEvent
      try {
        event = JSON.parse(payload) as StreamEvent
      } catch {
        // Ignore malformed frames and keep the stream alive.
        continue
      }
      onEvent(event)
    }
  }
}

function ChatAssistant() {
  const [messages, setMessages] = useState<ChatMessagePublic[]>([])
  const [selectedDocId, setSelectedDocId] = useState<string>(ALL_DOCS)
  const [question, setQuestion] = useState("")
  const [isStreaming, setIsStreaming] = useState(false)
  const seeded = useRef(false)
  const bottomRef = useRef<HTMLDivElement>(null)
  const queryClient = useQueryClient()
  const { showSuccessToast, showErrorToast } = useCustomToast()

  const quotaQuery = useQuery({
    queryKey: ["chatQuota"],
    queryFn: async () => (await ChatService.readChatQuota()).data,
  })

  const historyQuery = useQuery({
    queryKey: ["chatHistory"],
    queryFn: async () => (await ChatService.readChatHistory()).data,
  })

  const docsQuery = useQuery({
    queryKey: ["knowledgeDocs", "chat-selector"],
    queryFn: async () =>
      (
        await KnowledgeService.readKnowledgeDocs({
          query: { skip: 0, limit: 100 },
        })
      ).data,
  })

  const clearMutation = useMutation({
    mutationFn: () => ChatService.clearChatHistory(),
    onSuccess: () => {
      setMessages([])
      showSuccessToast("对话已清空")
      queryClient.invalidateQueries({ queryKey: ["chatHistory"] })
    },
    onError: handleError.bind(showErrorToast),
  })

  useEffect(() => {
    if (seeded.current || !historyQuery.data) return
    setMessages(historyQuery.data.data)
    seeded.current = true
  }, [historyQuery.data])

  // Keep the newest bubble in view while answers stream in.
  useEffect(() => {
    if (messages.length === 0 && !isStreaming) return
    requestAnimationFrame(() => {
      bottomRef.current?.scrollIntoView({ block: "end" })
    })
  }, [messages, isStreaming])

  const remaining = quotaQuery.data?.remaining ?? 0
  const limit = quotaQuery.data?.limit ?? 20
  const docs = docsQuery.data?.data ?? []
  const canSend = !isStreaming && remaining > 0 && question.trim().length > 0

  const streamAnswer = async (text: string) => {
    const accessToken = localStorage.getItem("access_token")
    setIsStreaming(true)

    const userMessage: ChatMessagePublic = {
      id: `local-user-${Date.now()}`,
      role: "user",
      content: text,
      created_at: new Date().toISOString(),
    }
    const assistantId = `local-assistant-${Date.now()}`
    const assistantMessage: ChatMessagePublic = {
      id: assistantId,
      role: "assistant",
      content: "",
      created_at: new Date().toISOString(),
    }
    setMessages((prev) => [...prev, userMessage, assistantMessage])
    setQuestion("")

    const appendDelta = (delta: string) => {
      setMessages((prev) =>
        prev.map((message) =>
          message.id === assistantId
            ? { ...message, content: message.content + delta }
            : message,
        ),
      )
    }

    try {
      const response = await fetch(`${API_URL}/api/v1/chat/stream`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
        },
        body: JSON.stringify({
          question: text,
          doc_ids: selectedDocId === ALL_DOCS ? null : [selectedDocId],
        }),
      })

      if (!response.ok) {
        const detail = await response
          .json()
          .then((data) =>
            typeof data?.detail === "string" ? data.detail : null,
          )
          .catch(() => null)
        throw new Error(detail ?? `请求失败（${response.status}）`)
      }

      await consumeSseStream(response, (event) => {
        if (event.type === "delta") appendDelta(event.text)
        if (event.type === "error") {
          throw new Error(event.message)
        }
      })
    } catch (error) {
      setMessages((prev) =>
        prev.filter(
          (message) => message.id !== assistantId || message.content.length > 0,
        ),
      )
      showErrorToast(
        error instanceof Error ? error.message : "AI 助手暂时不可用",
      )
    } finally {
      setIsStreaming(false)
      queryClient.invalidateQueries({ queryKey: ["chatQuota"] })
      queryClient.invalidateQueries({ queryKey: ["chatHistory"] })
    }
  }

  const submit = () => {
    if (!canSend) return
    void streamAnswer(question.trim())
  }

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight">
          <Sparkles className="size-6" />
          AI Assistant
        </h1>
        <p className="text-muted-foreground">
          基于你的知识库文档回答问题，每个账号每天可使用 {limit} 次免费提问。
        </p>
      </div>

      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex flex-1 flex-col gap-2 sm:max-w-md">
          <label
            htmlFor="chat-doc-select"
            className="text-sm font-medium text-muted-foreground"
          >
            参考文档
          </label>
          <Select
            value={selectedDocId}
            onValueChange={setSelectedDocId}
            disabled={isStreaming}
          >
            <SelectTrigger id="chat-doc-select" className="w-full">
              <SelectValue placeholder="选择参考文档" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={ALL_DOCS}>全部文档</SelectItem>
              {docs.map((doc) => (
                <SelectItem key={doc.id} value={doc.id}>
                  {doc.title}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>

        <div className="flex items-center gap-2">
          <Badge
            variant={remaining > 0 ? "secondary" : "destructive"}
            className="h-9 px-3 text-sm"
          >
            剩余 {remaining} / {limit} 次
          </Badge>
          <Button
            type="button"
            variant="outline"
            disabled={isStreaming || clearMutation.isPending}
            onClick={() => clearMutation.mutate()}
          >
            {clearMutation.isPending ? (
              <LoaderCircle className="animate-spin" />
            ) : (
              <Trash2 />
            )}
            清空对话
          </Button>
        </div>
      </div>

      <Card className="flex flex-col">
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Bot className="size-5" />
            对话
          </CardTitle>
          <CardDescription>
            {docs.length === 0
              ? "你还没有上传文档，先到 Knowledge Base 上传资料效果更好。"
              : "回答会参考所选文档，并保留历史记录。"}
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="flex min-h-[24rem] max-h-[55vh] flex-col gap-4 overflow-y-auto rounded-md bg-muted/30 p-4">
            {messages.length === 0 && !isStreaming ? (
              <div className="flex flex-1 flex-col items-center justify-center gap-3 py-12 text-center">
                <div className="flex size-12 items-center justify-center rounded-full bg-muted">
                  <Sparkles className="size-6 text-muted-foreground" />
                </div>
                <div>
                  <p className="font-medium">开始你的第一个问题</p>
                  <p className="text-sm text-muted-foreground">
                    例如：总结一下运营手册里的关键流程。
                  </p>
                </div>
              </div>
            ) : (
              messages.map((message) => (
                <div
                  key={message.id}
                  className={`flex gap-2 ${
                    message.role === "user" ? "justify-end" : "justify-start"
                  }`}
                >
                  {message.role !== "user" && (
                    <div className="flex size-8 shrink-0 items-center justify-center rounded-full bg-primary/10 text-primary">
                      <Bot className="size-4" />
                    </div>
                  )}
                  <div
                    className={`max-w-[80%] rounded-lg px-3 py-2 text-sm leading-6 whitespace-pre-wrap break-words ${
                      message.role === "user"
                        ? "bg-primary text-primary-foreground"
                        : "border bg-background"
                    }`}
                  >
                    {message.content || (
                      <span className="inline-flex items-center gap-2 text-muted-foreground">
                        <LoaderCircle className="size-3 animate-spin" />
                        正在思考…
                      </span>
                    )}
                    {isStreaming &&
                      message.role !== "user" &&
                      message.content && (
                        <span className="ml-0.5 inline-block h-4 w-1.5 animate-pulse rounded-sm bg-primary align-bottom" />
                      )}
                  </div>
                  {message.role === "user" && (
                    <div className="flex size-8 shrink-0 items-center justify-center rounded-full bg-muted">
                      <User className="size-4" />
                    </div>
                  )}
                </div>
              ))
            )}
            <div ref={bottomRef} />
          </div>
        </CardContent>
      </Card>

      <div className="flex flex-col gap-2">
        <Textarea
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey) {
              event.preventDefault()
              submit()
            }
          }}
          placeholder={
            remaining > 0
              ? "输入问题，Enter 发送，Shift + Enter 换行"
              : "今日免费额度已用完，明天再来试试吧"
          }
          rows={3}
          disabled={isStreaming || remaining <= 0}
          aria-label="向 AI 运营助手提问"
        />
        <div className="flex items-center justify-between">
          <p className="text-xs text-muted-foreground">
            AI 回答仅基于所选知识库文档，仅供参考。
          </p>
          <Button
            type="button"
            onClick={submit}
            disabled={!canSend}
            className="min-w-28"
          >
            {isStreaming ? (
              <>
                <LoaderCircle className="animate-spin" />
                生成中
              </>
            ) : (
              <>
                <Send />
                发送
              </>
            )}
          </Button>
        </div>
      </div>
    </div>
  )
}
