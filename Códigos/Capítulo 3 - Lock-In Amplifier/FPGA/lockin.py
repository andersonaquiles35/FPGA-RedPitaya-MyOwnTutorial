import os
import sys
import time

ADDR_CICLOS     = "0x40701000"
ADDR_RES_BAIXO  = "0x40703000"
ADDR_RES_ALTO   = "0x40704000"

def set_ciclos(numero_de_ciclos):
    os.system(f"monitor {ADDR_CICLOS} {numero_de_ciclos}")

def ler_resultado_64bits():
    """Lê as duas partes da memória e junta num número de 64 bits imenso."""
    hex_baixo = os.popen(f"monitor {ADDR_RES_BAIXO}").read().strip()
    hex_alto = os.popen(f"monitor {ADDR_RES_ALTO}").read().strip()
   
    if not hex_baixo or not hex_alto:
        return 0
       
    baixo = int(hex_baixo, 16)
    alto = int(hex_alto, 16)
   
    # Costura as duas partes matemáticas
    valor_64 = (alto << 32) | baixo
   
    # Converte para número com sinal considerando o limite de 64 bits
    if valor_64 >= 2**63:
        valor_64 -= 2**64
       
    return valor_64

if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Uso correto: python3 a.py <numero_de_ciclos> <frequencia_aom_hz>")
        print("Exemplo: python3 a.py 100000 5000")
        sys.exit(1)
   
    ciclos_alvo = int(sys.argv[1])
    freq_aom_hz = float(sys.argv[2])

    print(f"[*] Configurando FPGA para {ciclos_alvo} ciclos. Frequência do AOM: {freq_aom_hz} Hz")
    set_ciclos(ciclos_alvo)

    tempo_estimado = ciclos_alvo / freq_aom_hz
    print(f"[*] Aguardando {tempo_estimado:.2f} segundos para a integração...")
    time.sleep(tempo_estimado + 0.2)

    # Lê o resultado monstro de 64 bits
    sinal_limpo = ler_resultado_64bits()

    # Cálculos Matemáticos
    media_por_ciclo = sinal_limpo / ciclos_alvo if ciclos_alvo > 0 else 0
    clocks_meio_ciclo = 125000000 / (2 * freq_aom_hz)
    amplitude_digital = media_por_ciclo / clocks_meio_ciclo
    amplitude_mV = amplitude_digital * (1000 / 8191)

    print("\n========================================")
    print(f"Soma Total de 64-bits    : {sinal_limpo}")
    print(f"Média bruta por ciclo    : {media_por_ciclo:.2f}")
    print(f"Sinal Extraído (Lock-in) : {amplitude_mV:.4f} mV")
    print("========================================\n")