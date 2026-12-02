# Contrato do adaptador meteorológico

## Provedor de desenvolvimento

O MVP usa **Open-Meteo** como provedor inicial, por meio de um adaptador HTTP em `smarthail/weather_api.py`. A consulta de demonstração usa observações atuais e variáveis horárias. A implementação não exige chave de API para o endpoint público configurado; condições de uso e limites do serviço devem ser verificados antes de uso contínuo ou comercial.

Para habilitar a consulta:

- Configure `SMARTHAIL_LATITUDE` e `SMARTHAIL_LONGITUDE`, ou preencha `location` em `settings.json`.
- Opcionalmente configure `SMARTHAIL_WEATHER_TIMEOUT_SECONDS` e `SMARTHAIL_WEATHER_API_URL`.
- Execute `python run_demo.py --weather`.

Uma falha de consulta é registrada como `weather_error` e mostrada no resultado; não é convertida em risco baixo.

## Objetivo

Isolar as particularidades de cada API meteorológica do restante do SmartHail. O adaptador consulta o provedor, valida a resposta e a converte para o formato interno definido em `weather_schema.json`.

## Responsabilidades

- Receber localização e intervalo temporal solicitados.
- Consultar o provedor e respeitar seus limites e requisitos de autenticação.
- Converter unidades e nomes específicos do provedor para os nomes e unidades canônicos do esquema interno.
- Identificar se cada registro é observação ou previsão e preservar os horários fornecidos pela fonte.
- Preservar, quando possível, a resposta original e a identificação do provedor para auditoria.
- Informar falhas de rede, autenticação, limite de requisições e resposta inválida de forma explícita.

## Interface lógica

**Entrada:** localização (latitude e longitude) e janela temporal desejada.

**Saída:** zero ou mais registros normalizados, cada um com origem `weather_api`, localização, horário de registro, tipo (`observation` ou `forecast`) e medidas disponíveis.

Uma resposta vazia não deve ser convertida em risco baixo nem em autorização para acionar o dispositivo. O chamador deve conseguir distinguir resposta vazia de falha de consulta.

## Regras de conversão

- Temperatura em graus Celsius (`temperature_c`).
- Umidade relativa em porcentagem (`relative_humidity_pct`).
- Probabilidade de precipitação em porcentagem (`precipitation_probability_pct`).
- Intensidade de precipitação em milímetros por hora (`precipitation_mm_h`).
- Velocidade do vento em metros por segundo (`wind_speed_m_s`).
- Condição textual é informativa e não substitui medidas numéricas.
- Não inventar ou inferir medidas que o provedor não retornou.

## Decisões pendentes

O Open-Meteo é apenas a escolha de desenvolvimento. Provedor de produção, plano de acesso, frequência de consulta, política de cache e estratégia de credenciais ainda devem ser definidos. Segredos não devem ser armazenados no repositório nem incluídos nos registros.