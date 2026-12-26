/** 管理估价页的价格中心、折扣、人物与精炼场地设置，并加载人物列表。 */

import { useCallback, useState } from "react";
import { apiGet } from "../../../lib/api";
import type { CharactersResp } from "../types";

export function useEstimateConfig() {
  const [hub, setHub] = useState("Jita");
  const [discount, setDiscount] = useState(1.0);
  const [characters, setCharacters] = useState<string[]>([]);
  const [charName, setCharName] = useState("");
  const [isPlayerFacility, setIsPlayerFacility] = useState(false);

  const loadCharacters = useCallback(() => {
    void apiGet<CharactersResp>("/api/system/characters")
      .then((res) => {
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
