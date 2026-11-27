async (limit) => {
  const total = Math.min(document.documentElement.scrollHeight, limit);
  for (let y = 0; y < total; y += 700) {
    window.scrollTo(0, y);
    await new Promise((resolve) => setTimeout(resolve, 120));
  }
  window.scrollTo(0, 0);
  await new Promise((resolve) => setTimeout(resolve, 400));
}
