// Provider responses can predate the current panel language. Translate only
// known diagnostics, keeping arbitrary provider details intact.
const english = new Map<string, string>([
  ["API-ключ отклонён провайдером.", "The provider rejected the API key."],
  ["Провайдер временно ограничил запросы.", "The provider temporarily limited requests."],
  ["Сервер не ответил вовремя (таймаут). Проверь, запущен ли сервис.", "The server timed out. Check that the service is running."],
  ["Провайдер недоступен (ошибка соединения).", "Provider unavailable (connection error)."],
  ["Не удалось связаться с провайдером.", "Could not reach the provider."],
  ["Неизвестный провайдер.", "Unknown provider."],
  ["Сначала сохрани API-ключ.", "Save the API key first."],
  ["Не указан URL или account_id провайдера.", "The provider URL or account ID is missing."],
  ["Ключ принят, но у аккаунта нет квоты — проверь баланс и биллинг у провайдера.", "The key is valid, but the account is out of quota. Check your balance and billing."],
  ["Провайдер не предложил ни одной модели.", "The provider returned no models."],
  ["В models/text_encoders нет совместимых моделей Qwen.", "No compatible Qwen models found in models/text_encoders."],
]);
const russian = new Map(Array.from(english, ([ru, en]) => [en, ru]));

export function providerMessage(message: string, lang: string): string {
  return (lang === "ru" ? russian : english).get(message) ?? message;
}
