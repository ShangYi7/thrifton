import { ProductDetail } from "../../../components/ProductDetail";

/** 用 route 參數載入實際刊登，刪除狀態由 API 區分。 */
export default async function ProductPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return <ProductDetail key={id} id={id} />;
}
