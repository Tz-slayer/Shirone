import assert from "node:assert/strict";
import { test } from "node:test";
import { getMarkdownStylesheetAssets } from "../../../../src/utils/markdown-assets.ts";
import { siteMarkdownProcessor } from "../../../../src/utils/markdown-processor.mjs";

const renderer = await siteMarkdownProcessor.createRenderer({});
const pictures = [
	"![点击文件](/test/first.png)",
	'![菜单](/test/second.png "点击三个点")',
	"![保存](/test/third.png)",
].join("\n");
const flow = `:::flow\n${pictures}\n:::`;

test("renders numbered screenshots in source order with a shared lightbox group", async () => {
	const { code, metadata } = await renderer.render(flow);
	assert.match(code, /<ol class="image-grid m3-flow__list not-prose"/);
	assert.equal(code.match(/class="m3-flow__item"/g)?.length, 3);
	assert.equal(code.match(/class="m3-flow__index"/g)?.length, 3);
	assert.equal(code.match(/class="m3-flow__arrow"/g)?.length, 2);
	assert.match(code, /data-count="3"/);
	assert.match(code, /点击三个点/);
	assert.match(code, /--image-grid-fit: contain/);
	assert.match(code, /--image-grid-aspect-ratio: 9 \/ 16/);
	const groups = code.match(/data-fancybox="image-grid-[^"]+"/g);
	assert.equal(groups?.length, 3);
	assert.equal(new Set(groups).size, 1);
	assert.ok(code.indexOf("/test/first.png") < code.indexOf("/test/second.png"));
	assert.ok(code.indexOf("/test/second.png") < code.indexOf("/test/third.png"));
	assert.deepEqual(metadata.frontmatter.markdownSyntaxes.syntaxes, [
		"flow",
		"image-grid",
		"image-presentation",
	]);
	const assets = await getMarkdownStylesheetAssets(
		metadata.frontmatter.markdownSyntaxes,
	);
	assert.ok(
		assets.some(
			({ pack, css }) => pack === "flow" && css.includes("@container"),
		),
	);
	assert.ok(assets.some(({ pack }) => pack === "image-grids"));
});

test("supports flow nested in a four-colon steps container without losing later steps", async () => {
	const nested = `::::steps{title="安装"}\n1. **保存文件**\n\n${flow
		.split("\n")
		.map((line) => "   " + line)
		.join("\n")}\n\n2. **找到文件**\n::::`;
	const { code, metadata } = await renderer.render(nested);
	assert.equal(code.match(/class="m3-steps__item"/g)?.length, 2);
	assert.equal(code.match(/class="m3-flow__item"/g)?.length, 3);
	assert.match(code, /找到文件/);
	assert.ok(metadata.frontmatter.markdownSyntaxes.syntaxes.includes("steps"));
	assert.ok(metadata.frontmatter.markdownSyntaxes.syntaxes.includes("flow"));
});

test("supports a single picture without an arrow and distinct lightbox groups", async () => {
	const { code } = await renderer.render(
		":::flow\n![单张](/test/a.png)\n:::\n\n:::flow\n![另一张](/test/b.png)\n:::",
	);
	assert.equal(code.match(/data-count="1"/g)?.length, 2);
	assert.doesNotMatch(code, /m3-flow__arrow/);
	const groups = code.match(/data-fancybox="image-grid-[^"]+"/g);
	assert.equal(new Set(groups).size, 2);
});

test("preserves ordinary content when a flow includes prose or no images", async () => {
	const { code } = await renderer.render(
		":::flow\n说明文字\n\n![图片](/test/a.png)\n:::",
	);
	assert.match(code, /说明文字/);
	assert.match(code, /<img/);
	assert.doesNotMatch(code, /m3-flow__list/);
	const empty = await renderer.render(":::flow\n:::");
	assert.equal(empty.code.trim(), "");
});
