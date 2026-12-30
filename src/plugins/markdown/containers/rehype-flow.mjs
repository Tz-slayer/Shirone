import { h } from "hastscript";
import { ImageGridComponent } from "../../rehype-component-image-grid.mjs";

function isWhitespace(node) {
	return node.type === "text" && !node.value.trim();
}

// Accept images on consecutive lines or in separate paragraphs. Never discard
// unrelated text or nested components by silently collecting their images.
function isImageParagraph(node) {
	return (
		node.type === "element" &&
		node.tagName === "p" &&
		node.children.every(
			(child) =>
				isWhitespace(child) ||
				(child.type === "element" && child.tagName === "img"),
		)
	);
}

/**
 * An ordered screenshot flow. Reuse the gallery's image fitting, image asset
 * processing and lightbox grouping, then add semantic numbering and connectors.
 */
export function FlowComponent(properties, children, context) {
	const content = children.filter(
		(node) => !isWhitespace(node) && node.type !== "comment",
	);
	if (content.length === 0) return [];
	if (!content.every(isImageParagraph)) return children;

	const gallery = ImageGridComponent(
		{ aspect: properties?.aspect ?? "9/16", fit: "contain" },
		content,
		context,
	);
	const figures = gallery.children;
	if (!figures.length || figures.some((node) => node.tagName !== "figure"))
		return children;

	const items = figures.map((figure, index) => {
		const link = figure.children.find((node) => node.tagName === "a");
		const caption = figure.children.find(
			(node) => node.tagName === "figcaption",
		);
		const label = h("figcaption", { class: "m3-flow__caption" }, [
			h(
				"span",
				{ class: "m3-flow__index", "aria-hidden": "true" },
				String(index + 1),
			),
			h("span", { class: "m3-flow__label" }, caption?.children ?? []),
		]);
		figure.children = [label, link];
		return h("li", { class: "m3-flow__item" }, [
			figure,
			...(index < figures.length - 1
				? [h("span", { class: "m3-flow__arrow", "aria-hidden": "true" })]
				: []),
		]);
	});
	return h("div", { class: "m3-flow" }, [
		h(
			"ol",
			{
				class: "image-grid m3-flow__list not-prose",
				"data-count": String(items.length),
				role: "list",
				style: gallery.properties.style,
			},
			items,
		),
	]);
}
