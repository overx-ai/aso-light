import { afterEach, describe, expect, it, vi } from "vitest";

import api from "@/lib/api";
import { saveProductTexts } from "@/lib/productTexts";

const PATH = "/apps/1/iaps/2/localizations";
const text = (locale: string) => ({ id: `id-${locale}`, locale, name: "N", description: "D" });
const saved = [text("en-US"), text("de-DE"), text("ja")];
const answer = { created: 0, updated: 3, localizations: saved, failed: 0, errors: [] };

function fakeApi(refuse: string[] = []) {
  const post = vi.spyOn(api, "post").mockResolvedValue({ data: answer });
  const remove = vi.spyOn(api, "delete").mockImplementation(async (url) => {
    if (refuse.some((id) => url.endsWith(id))) {
      throw { response: { data: { detail: "The last language cannot be deleted" } } };
    }
    return { data: null };
  });
  return { post, remove };
}

afterEach(() => vi.restoreAllMocks());

describe("saveProductTexts", () => {
  it("deletes a removed language by its id, after the texts were saved", async () => {
    const { post, remove } = fakeApi();

    const result = await saveProductTexts(PATH, { saved, items: [text("en-US")], removed: [text("ja")] });

    expect(remove.mock.calls).toEqual([[`${PATH}/id-ja`]]);
    expect(post.mock.invocationCallOrder[0]).toBeLessThan(remove.mock.invocationCallOrder[0]);
    expect(result).toMatchObject({ updated: 3, deleted: 1, notDeleted: [] });
    expect(result.localizations.map((l) => l.locale)).toEqual(["en-US", "de-DE"]);
  });

  it("sends no texts when languages were only removed", async () => {
    const { post } = fakeApi();

    const result = await saveProductTexts(PATH, { saved, items: [], removed: [text("ja")] });

    expect(post).not.toHaveBeenCalled();
    expect(result.localizations.map((l) => l.locale)).toEqual(["en-US", "de-DE"]);
  });

  it("keeps a language that was not deleted, with the reason, and goes on", async () => {
    fakeApi(["id-de-DE"]);

    const result = await saveProductTexts(PATH, { saved, items: [], removed: [text("de-DE"), text("ja")] });

    expect(result.deleted).toBe(1);
    expect(result.notDeleted).toEqual(["de-DE: The last language cannot be deleted"]);
    expect(result.localizations.map((l) => l.locale)).toEqual(["en-US", "de-DE"]);
  });

  it.each([
    ["th", "th-TH"],
    ["us-US", "en-US"],
  ])("does not delete the text that a new row %s was saved into", async (added, removed) => {
    const { post, remove } = fakeApi();
    post.mockResolvedValue({ data: { ...answer, localizations: [text("ja"), text(removed)] } });

    const result = await saveProductTexts(PATH, {
      saved: [text("ja"), text(removed)],
      items: [text("ja"), text(added)],
      removed: [text(removed)],
    });

    expect(remove).not.toHaveBeenCalled();
    expect(result.notDeleted).toEqual([`${removed}: ${added} was not saved as a text of its own`]);
  });

  it("deletes a removed variant when another one got its own text", async () => {
    const { post, remove } = fakeApi();
    post.mockResolvedValue({ data: { ...answer, localizations: [text("en-GB"), text("en-US")] } });

    await saveProductTexts(PATH, {
      saved: [text("en-US")],
      items: [text("en-GB")],
      removed: [text("en-US")],
    });

    expect(remove.mock.calls).toEqual([[`${PATH}/id-en-US`]]);
  });

  it("deletes nothing when the texts could not be saved", async () => {
    const { post, remove } = fakeApi();
    post.mockRejectedValue(new Error("Network Error"));

    await expect(
      saveProductTexts(PATH, { saved, items: [text("en-US")], removed: [text("ja")] }),
    ).rejects.toThrow("Network Error");
    expect(remove).not.toHaveBeenCalled();
  });
});
