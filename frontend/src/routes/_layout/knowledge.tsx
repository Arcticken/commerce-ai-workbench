import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"
import {
  BookOpen,
  ChevronLeft,
  ChevronRight,
  Eye,
  FileText,
  LoaderCircle,
  Trash2,
  Upload,
} from "lucide-react"
import { useEffect, useRef, useState } from "react"

import { type KnowledgeDocPublic, KnowledgeService } from "@/client"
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
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import useCustomToast from "@/hooks/useCustomToast"
import { handleError } from "@/utils"

const PAGE_SIZE = 10
const MAX_FILE_SIZE = 5 * 1024 * 1024

export const Route = createFileRoute("/_layout/knowledge")({
  component: KnowledgeBase,
  head: () => ({
    meta: [{ title: "Knowledge Base - FastAPI Template" }],
  }),
})

function KnowledgeBase() {
  const inputRef = useRef<HTMLInputElement>(null)
  const [selectedFile, setSelectedFile] = useState<File | null>(null)
  const [skip, setSkip] = useState(0)
  const [previewDoc, setPreviewDoc] = useState<KnowledgeDocPublic | null>(null)
  const [deleteDoc, setDeleteDoc] = useState<KnowledgeDocPublic | null>(null)
  const queryClient = useQueryClient()
  const { showSuccessToast, showErrorToast } = useCustomToast()

  const docsQuery = useQuery({
    queryKey: ["knowledgeDocs", skip],
    queryFn: async () =>
      (
        await KnowledgeService.readKnowledgeDocs({
          query: { skip, limit: PAGE_SIZE },
        })
      ).data,
  })

  const previewQuery = useQuery({
    queryKey: ["knowledgeDoc", previewDoc?.id],
    queryFn: async () => {
      if (!previewDoc) throw new Error("No document selected")
      return (
        await KnowledgeService.readKnowledgeDoc({
          path: { doc_id: previewDoc.id },
        })
      ).data
    },
    enabled: Boolean(previewDoc),
  })

  const uploadMutation = useMutation({
    mutationFn: (file: File) =>
      KnowledgeService.uploadKnowledgeDoc({ body: { file } }),
    onSuccess: () => {
      showSuccessToast("文档上传成功")
      setSelectedFile(null)
      if (inputRef.current) inputRef.current.value = ""
      setSkip(0)
      queryClient.invalidateQueries({ queryKey: ["knowledgeDocs"] })
    },
    onError: handleError.bind(showErrorToast),
  })

  const deleteMutation = useMutation({
    mutationFn: (docId: string) =>
      KnowledgeService.deleteKnowledgeDoc({ path: { doc_id: docId } }),
    onSuccess: () => {
      showSuccessToast("文档已删除")
      setDeleteDoc(null)
      queryClient.invalidateQueries({ queryKey: ["knowledgeDocs"] })
    },
    onError: handleError.bind(showErrorToast),
  })

  const count = docsQuery.data?.count ?? 0
  const pageCount = Math.max(1, Math.ceil(count / PAGE_SIZE))
  const currentPage = Math.floor(skip / PAGE_SIZE) + 1

  useEffect(() => {
    if (docsQuery.data?.data.length === 0 && skip > 0) {
      setSkip(Math.max(0, skip - PAGE_SIZE))
    }
  }, [docsQuery.data, skip])

  const chooseFile = (file?: File) => {
    if (!file) return
    if (!/\.(txt|md|pdf)$/i.test(file.name)) {
      showErrorToast("仅支持 .txt、.md 和 .pdf 文件")
      return
    }
    if (file.size > MAX_FILE_SIZE) {
      showErrorToast("文件不能超过 5MB")
      return
    }
    setSelectedFile(file)
  }

  const uploadSelectedFile = () => {
    if (selectedFile) uploadMutation.mutate(selectedFile)
  }

  const formatDate = (value?: string | null) => {
    if (!value) return "—"
    return new Intl.DateTimeFormat(undefined, {
      dateStyle: "medium",
      timeStyle: "short",
    }).format(new Date(value))
  }

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Knowledge Base</h1>
        <p className="text-muted-foreground">
          上传和管理运营手册、制度文档，支持 TXT、Markdown 和 PDF。
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Upload className="size-5" />
            上传文档
          </CardTitle>
          <CardDescription>
            单个文件最大 5MB。PDF 将提取其中可读取的文本内容。
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-4 sm:flex-row sm:items-center">
          <input
            ref={inputRef}
            type="file"
            accept=".txt,.md,.pdf,text/plain,text/markdown,application/pdf"
            className="sr-only"
            aria-label="选择知识库文档"
            onChange={(event) => chooseFile(event.target.files?.[0])}
          />
          <div className="flex min-h-20 flex-1 items-center gap-3 rounded-lg border border-dashed p-4">
            <div className="flex size-10 shrink-0 items-center justify-center rounded-md bg-muted">
              <FileText className="size-5 text-muted-foreground" />
            </div>
            <div className="min-w-0 flex-1">
              <p className="truncate text-sm font-medium">
                {selectedFile?.name ?? "选择要上传的文档"}
              </p>
              <p className="text-xs text-muted-foreground">
                {selectedFile
                  ? `${(selectedFile.size / 1024 / 1024).toFixed(2)} MB`
                  : "支持 .txt、.md、.pdf，最大 5MB"}
              </p>
            </div>
            <Button
              type="button"
              variant="outline"
              onClick={() => inputRef.current?.click()}
              disabled={uploadMutation.isPending}
            >
              选择文件
            </Button>
          </div>
          <Button
            type="button"
            onClick={uploadSelectedFile}
            disabled={!selectedFile || uploadMutation.isPending}
            className="sm:min-w-32"
          >
            {uploadMutation.isPending ? (
              <>
                <LoaderCircle className="animate-spin" />
                上传中
              </>
            ) : (
              <>
                <Upload />
                上传文档
              </>
            )}
          </Button>
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="flex flex-row items-center justify-between gap-4">
          <div>
            <CardTitle className="flex items-center gap-2">
              <BookOpen className="size-5" />
              我的文档
            </CardTitle>
            <CardDescription>共 {count} 份文档</CardDescription>
          </div>
          {count > 0 && (
            <div className="flex items-center gap-2">
              <Button
                type="button"
                variant="outline"
                size="icon"
                aria-label="上一页"
                disabled={skip === 0 || docsQuery.isFetching}
                onClick={() => setSkip(Math.max(0, skip - PAGE_SIZE))}
              >
                <ChevronLeft />
              </Button>
              <span className="min-w-16 text-center text-sm text-muted-foreground">
                {currentPage} / {pageCount}
              </span>
              <Button
                type="button"
                variant="outline"
                size="icon"
                aria-label="下一页"
                disabled={currentPage >= pageCount || docsQuery.isFetching}
                onClick={() => setSkip(skip + PAGE_SIZE)}
              >
                <ChevronRight />
              </Button>
            </div>
          )}
        </CardHeader>
        <CardContent>
          {docsQuery.isPending ? (
            <div className="flex items-center justify-center py-12 text-muted-foreground">
              <LoaderCircle className="mr-2 size-4 animate-spin" />
              正在加载文档…
            </div>
          ) : docsQuery.isError ? (
            <div className="flex flex-col items-center gap-3 py-10 text-center">
              <p className="text-sm text-destructive">文档列表加载失败</p>
              <Button variant="outline" onClick={() => docsQuery.refetch()}>
                重试
              </Button>
            </div>
          ) : docsQuery.data.data.length === 0 ? (
            <div className="flex flex-col items-center gap-3 py-12 text-center">
              <div className="flex size-12 items-center justify-center rounded-full bg-muted">
                <FileText className="size-6 text-muted-foreground" />
              </div>
              <div>
                <p className="font-medium">还没有文档</p>
                <p className="text-sm text-muted-foreground">
                  上传运营手册或制度文档后，它们会显示在这里。
                </p>
              </div>
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>标题</TableHead>
                  <TableHead>格式</TableHead>
                  <TableHead>字数</TableHead>
                  <TableHead>上传时间</TableHead>
                  <TableHead className="text-right">操作</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {docsQuery.data.data.map((doc) => (
                  <TableRow key={doc.id}>
                    <TableCell className="max-w-72">
                      <span
                        className="block truncate font-medium"
                        title={doc.title}
                      >
                        {doc.title}
                      </span>
                    </TableCell>
                    <TableCell>
                      <Badge variant="secondary">
                        {doc.file_type.toUpperCase()}
                      </Badge>
                    </TableCell>
                    <TableCell>{doc.char_count.toLocaleString()}</TableCell>
                    <TableCell>{formatDate(doc.created_at)}</TableCell>
                    <TableCell>
                      <div className="flex justify-end gap-1">
                        <Button
                          type="button"
                          variant="ghost"
                          size="sm"
                          onClick={() => setPreviewDoc(doc)}
                        >
                          <Eye />
                          预览正文
                        </Button>
                        <Button
                          type="button"
                          variant="ghost"
                          size="sm"
                          className="text-destructive hover:text-destructive"
                          onClick={() => setDeleteDoc(doc)}
                        >
                          <Trash2 />
                          删除
                        </Button>
                      </div>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      <Dialog
        open={Boolean(previewDoc)}
        onOpenChange={(open) => {
          if (!open) setPreviewDoc(null)
        }}
      >
        <DialogContent className="max-h-[85vh] overflow-y-auto sm:max-w-3xl">
          <DialogHeader>
            <DialogTitle className="break-all">
              {previewQuery.data?.title ?? previewDoc?.title ?? "文档预览"}
            </DialogTitle>
            <DialogDescription>
              {previewDoc?.file_type.toUpperCase()} 文档 · 提取后的纯文本
            </DialogDescription>
          </DialogHeader>
          {previewQuery.isPending ? (
            <div className="flex items-center justify-center py-12 text-muted-foreground">
              <LoaderCircle className="mr-2 size-4 animate-spin" />
              正在加载正文…
            </div>
          ) : previewQuery.isError ? (
            <p className="py-8 text-center text-sm text-destructive">
              正文加载失败，请关闭后重试。
            </p>
          ) : (
            <pre className="max-h-[55vh] overflow-auto rounded-md bg-muted p-4 text-sm leading-6 whitespace-pre-wrap break-words">
              {previewQuery.data.content || "文档中没有可预览的文本内容。"}
            </pre>
          )}
        </DialogContent>
      </Dialog>

      <Dialog
        open={Boolean(deleteDoc)}
        onOpenChange={(open) => {
          if (!open && !deleteMutation.isPending) setDeleteDoc(null)
        }}
      >
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>删除文档</DialogTitle>
            <DialogDescription>
              确定删除“{deleteDoc?.title}”吗？此操作无法撤销。
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <DialogClose asChild>
              <Button variant="outline" disabled={deleteMutation.isPending}>
                取消
              </Button>
            </DialogClose>
            <Button
              variant="destructive"
              disabled={!deleteDoc || deleteMutation.isPending}
              onClick={() => deleteDoc && deleteMutation.mutate(deleteDoc.id)}
            >
              {deleteMutation.isPending && (
                <LoaderCircle className="animate-spin" />
              )}
              删除文档
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}
