// SPDX-License-Identifier: AGPL-3.0-only
import React, { useRef, useState } from "react";
import { Pagination } from "antd";
import MaterialIcon from "../MaterialIcon";
import * as api from "../api/marketplace/catalog";
import { Resource, ProductGrid, useResource, Feedback } from "./shared";
export function ProductResults({ filters, onProducts }) {
  const [page, setPage] = useState(1);
  const [error, setError] = useState();
  const cursors = useRef(new Map([[1, undefined]]));
  const r = useResource(async () => {
    let start = Math.max(
      ...[...cursors.current.keys()].filter((n) => n <= page),
    );
    let data;
    // Respect upstream opaque cursors; never guess or manufacture an offset token.
    for (let n = start; n <= page; n++) {
      data = await api.browseProducts({
        ...filters,
        after: cursors.current.get(n),
        includeTotal: true,
      });
      if (data.hasNextPage && !data.endCursor)
        throw Error(
          "The catalog did not return a pagination cursor. Try refreshing the first page.",
        );
      if (data.hasNextPage) cursors.current.set(n + 1, data.endCursor);
      if (n < page && !data.hasNextPage)
        throw Error(`Page ${page} is no longer available. Return to page 1.`);
    }
    onProducts?.(data.edges.map((e) => e.node));
    return data;
  }, [page], { keepPrevious: true });
  return (
    <Resource resource={r}>
      {(data) => {
        const known = Math.max(...cursors.current.keys());
        const total =
          data.totalCount ??
          (data.hasNextPage ? Math.max(known, page + 1) : page) * 24;
        const controls = (position) => (
          <div
            className="pagination product-pagination"
            aria-label={`Product pagination ${position}`}
          >
            <span>
              Page {page}
              {data.totalCount != null
                ? ` of ${Math.max(1, Math.ceil(data.totalCount / 24))}`
                : ""}
            </span>
            <Pagination
              current={page}
              total={total}
              pageSize={24}
              showSizeChanger={false}
              showQuickJumper
              disabled={r.loading}
              onChange={(n) => {
                if (n > 100) {
                  setError(
                    Error(
                      "Use filters to narrow results before jumping past page 100.",
                    ),
                  );
                  return;
                }
                setError();
                setPage(n);
              }}
              itemRender={(n, type, original) =>
                type === "prev" ? (
                  <MaterialIcon name="chevron_left" />
                ) : type === "next" ? (
                  <MaterialIcon name="chevron_right" />
                ) : (
                  original
                )
              }
            />
          </div>
        );
        return (
          <>
            <Feedback error={error} />
            {controls("top")}
            <ProductGrid products={data.edges.map((e) => e.node)} />
            {controls("bottom")}
          </>
        );
      }}
    </Resource>
  );
}
