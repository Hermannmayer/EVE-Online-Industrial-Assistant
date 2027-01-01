/** 管理估价页的价格中心、折扣、人物与精炼场地设置，并加载人物列表。 */

import { useCallback, useEffect, useRef, useState } from "react";
import { apiGet } from "../../../lib/api";
import { fetchCached, STALE_TIME } from "../../../lib/queryClient";
import { useMarketSources } from "../../../hooks/useMarketSources";
import type { CharactersResp } from "../types";

export function useEstimateConfig() {
  const { defaultSource } = useMarketSources();
  const [hub, setHubState] = useState("Jita");
  const hubPickedRef = useRef(false);
  const setHub = useCallback((next: string) => {
    hubPickedRef.current = true;
    setHubState(next);
  }, []);
  useEffect(() => {
    if (!hubPickedRef.current && defaultSource) {
      setHubState(defaultSource);
    }
  }, [defaultSource]);
  const [discount, setDiscount] = useState(1.0);
  const [characters, setCharacters] = useState<string[]>([]);
  const [charName, setCharName] = useState("");
  const [isPlayerFacility, setIsPlayerFacility] = useState(false);

  const charsReqRef = useRef(0);

  const loadCharacters = useCallback(() => {
    const reqId = ++charsReqRef.current;
    void fetchCached(
      ["system", "characters"],
      () => apiGet<CharactersResp>("/api/system/characters"),
      STALE_TIME.CATALOG
    )
      .then((res) => {
        if (reqId !== charsReqRef.current) return;
        const names = Array.isArray(res.names) ? res.names : [];
        if (names.length > 0) {
          setCharacters(names);
          const cur = res.data?.current;
          setCharName((prev) => (prev && names.includes(prev) ? prev : cur && names.includes(cur) ? cur : names[0]));
        }
      })
      .catch(() => {});
  }, []);

  return {
    hub,
    setHub,
    discount,
    setDiscount,
    characters,
    setCharacters,
    charName,
    setCharName,
    isPlayerFacility,
    setIsPlayerFacility,
    loadCharacters,
  };
}
