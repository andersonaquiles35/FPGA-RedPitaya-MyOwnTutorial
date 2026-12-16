import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext
import paramiko
import os
import threading
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation

SSH_CONFIG = {
    'host': 'rp-f0d214.local',
    'port': 22,
    'username': 'root',
    'password': 'root',
    'remote_path': '/root/config_eletrodos.txt',
    'script_path': '/root/gravador_memoria.py'
}

ELETRODOS_MAP = {
    'E1': 0, 'E2': 1, 'E3': 2, 'E4': 3, 
    'E5': 4, 'E6': 5, 'E7': 6, 'Laser de Ablação': 7
}
LISTA_ELETRODOS = [""] + list(ELETRODOS_MAP.keys())

def simular_instrucoes_fpga(timeline_ms):
    if not timeline_ms:
        return 0
        
    sorted_times = sorted(timeline_ms.keys())
    if sorted_times[0] > 0.0:
        sorted_times.insert(0, 0.0)

    instrucoes = 0
    for i in range(len(sorted_times)):
        t_curr = sorted_times[i]
        
        if i + 1 < len(sorted_times):
            duration_ms = sorted_times[i+1] - t_curr
            duration_us = duration_ms * 1000.0
        else:
            duration_us = 1.0 
            
        ticks = int(duration_us * 125.0)
        if ticks <= 0:
            ticks = 1
            
        while ticks > 0:
            instrucoes += 1
            if ticks > 0xFFFFFF:
                ticks -= 0xFFFFFF
            else:
                ticks = 0
                
    return instrucoes

def montar_timeline(ev_f1, ev_f2, ev_f3, N):
    timeline_ms = {}
    
    def add_event(t, el, est):
        if t not in timeline_ms:
            timeline_ms[t] = {}
        timeline_ms[t][el] = est

    for t, el, est in ev_f1:
        add_event(t, el, est)

    t_fim_fase1 = max([t for t, el, est in ev_f1], default=0.0)
    t_periodo = max([t for t, el, est in ev_f2], default=0.0)
    total_loop_duration = 0.0

    if N > 0 and t_periodo > 0:
        for k in range(N):
            offset_loop = t_fim_fase1 + (k * t_periodo)
            for t, el, est in ev_f2:
                add_event(offset_loop + t, el, est)
        total_loop_duration = N * t_periodo

    t_fim_fase2 = t_fim_fase1 + total_loop_duration

    for t, el, est in ev_f3:
        add_event(t_fim_fase2 + t, el, est)
        
    return timeline_ms

def calcular_max_n(ev_f1, ev_f2, ev_f3):
    low, high = 0, 1000000
    melhor_n = 0
    while low <= high:
        mid = (low + high) // 2
        timeline = montar_timeline(ev_f1, ev_f2, ev_f3, mid)
        if simular_instrucoes_fpga(timeline) <= 1024:
            melhor_n = mid
            low = mid + 1
        else:
            high = mid - 1
    return melhor_n

class AppStacking:
    def __init__(self, root):
        self.root = root
        self.root.title("Stacking Control - Penning-Trap")
        self.root.geometry("1420x920")
        
        self.bloquear_eventos = False
        self.fase1_entries = []
        self.fase2_entries = []
        self.fase3_entries = []
        
        self.criar_interface()
        self.marcar_como_nao_enviado()
    
    def criar_interface(self):
        main_container = ttk.Frame(self.root)
        main_container.pack(fill="both", expand=True, padx=12, pady=12)
        
        frame_top = ttk.Frame(main_container)
        frame_top.pack(fill="x", pady=(0, 10))
        
        self.criar_config_ssh(frame_top)
        self.criar_indicador_status(frame_top)
        
        frame_colunas = ttk.Frame(main_container)
        frame_colunas.pack(fill="both", expand=True, pady=5)
        
        self.criar_coluna(frame_colunas, "Fase 1: Configuração Inicial", self.fase1_entries, col=0)
        self.criar_coluna_loop(frame_colunas, "Fase 2: Loop (Stacking Automático)", self.fase2_entries, col=1)
        self.criar_coluna(frame_colunas, "Fase 3: Instrução Final", self.fase3_entries, col=2)
        
        frame_botoes = ttk.Frame(main_container)
        frame_botoes.pack(fill="x", pady=8)
        
        ttk.Label(frame_botoes, text="Rampa E7 OFF (ms):", font=("Arial", 9, "bold")).pack(side="left", padx=(5, 2))
        self.e7_ramp_var = tk.StringVar(value="10.0")
        self.e7_ramp_entry = ttk.Entry(frame_botoes, textvariable=self.e7_ramp_var, width=7)
        self.e7_ramp_entry.pack(side="left", padx=(0, 10))

        ttk.Button(frame_botoes, text="🔍 Verificar Capacidade (Máx N)", command=self.verificar_capacidade, width=28).pack(side="left", padx=5)
        ttk.Button(frame_botoes, text="📈 Visualizar Sequência", command=self.visualizar_sequencia, width=20).pack(side="left", padx=5)
        
        ttk.Label(frame_botoes, text="Duração Anim (s):", font=("Arial", 9, "bold")).pack(side="left", padx=(10, 2))
        self.duracao_anim_var = tk.StringVar(value="5")
        self.duracao_anim_entry = ttk.Entry(frame_botoes, textvariable=self.duracao_anim_var, width=6)
        self.duracao_anim_entry.pack(side="left", padx=(0, 5))

        ttk.Button(frame_botoes, text="🎬 Animar Sequência", command=self.animar_sequencia, width=20).pack(side="left", padx=5)
        
        btn_enviar = tk.Button(
            frame_botoes, 
            text="🚀 ENVIAR SEQUÊNCIA", 
            command=self.enviar_sequencia, 
            bg="#2E7D32", 
            fg="white", 
            font=("Arial", 10, "bold"), 
            padx=15, 
            pady=4,
            relief="raised",
            cursor="hand2"
        )
        btn_enviar.pack(side="left", padx=5)
        
        self.status_label = ttk.Label(frame_botoes, text="⚪ Aguardando Execução", foreground="black", font=("Arial", 9, "bold"))
        self.status_label.pack(side="right", padx=15)
        
        frame_log = ttk.LabelFrame(main_container, text="📋 Log de Execução")
        frame_log.pack(fill="both", expand=True, padx=2, pady=5)
        self.log_text = scrolledtext.ScrolledText(frame_log, font=("Courier", 10), height=8)
        self.log_text.pack(fill="both", expand=True, padx=5, pady=5)

    def criar_config_ssh(self, parent):
        frame_ssh = ttk.LabelFrame(parent, text="🔌 Configuração SSH & FPGA")
        frame_ssh.pack(side="left", fill="both", expand=True, padx=(0, 10))
        
        self.host_var = tk.StringVar(value=SSH_CONFIG['host'])
        self.host_var.trace_add("write", self.marcar_como_nao_enviado)
        
        self.pass_var = tk.StringVar(value=SSH_CONFIG['password'])
        self.pass_var.trace_add("write", self.marcar_como_nao_enviado)
        
        ttk.Label(frame_ssh, text="Host:").grid(row=0, column=0, sticky="w", padx=5, pady=5)
        self.host_entry = ttk.Entry(frame_ssh, textvariable=self.host_var, width=18)
        self.host_entry.grid(row=0, column=1, padx=5, pady=5)
        
        ttk.Label(frame_ssh, text="Senha:").grid(row=0, column=2, sticky="w", padx=5, pady=5)
        self.pass_entry = ttk.Entry(frame_ssh, textvariable=self.pass_var, width=14, show="*")
        self.pass_entry.grid(row=0, column=3, padx=5, pady=5)
        
        ttk.Button(frame_ssh, text="🚀 Inicializar FPGA", command=self.inicializar_fpga).grid(row=0, column=4, padx=10, pady=5)
        self.ssh_status = ttk.Label(frame_ssh, text="⚪ Não inicializado", foreground="gray", font=("Arial", 9, "bold"))
        self.ssh_status.grid(row=0, column=5, padx=5)

    def criar_indicador_status(self, parent):
        frame_indicador = ttk.LabelFrame(parent, text="📊 Status")
        frame_indicador.pack(side="right", fill="both")
        
        self.indicador_status = tk.Label(
            frame_indicador,
            text=" 🔴 NÃO ENVIADO ",
            bg="#D32F2F",
            fg="white",
            font=("Arial", 11, "bold"),
            padx=20,
            pady=8,
            relief="ridge",
            bd=2
        )
        self.indicador_status.pack(expand=True, padx=10, pady=5)

    def marcar_como_nao_enviado(self, *args):
        if getattr(self, 'bloquear_eventos', False):
            return
        self.indicador_status.config(text=" 🔴 NÃO ENVIADO ", bg="#D32F2F", fg="white")

    def marcar_como_enviado(self):
        self.indicador_status.config(text=" 🟢 ENVIADO ", bg="#008000", fg="white")

    def toggle_estado(self, btn):
        if btn.cget("text") == "OFF":
            btn.config(text="ON", bg="#90EE90", activebackground="#7CE07C")
        else:
            btn.config(text="OFF", bg="#FF9999", activebackground="#FF7777")
        self.marcar_como_nao_enviado()

    def criar_coluna(self, parent, titulo, lista_entries, col):
        frame = ttk.LabelFrame(parent, text=titulo)
        frame.grid(row=0, column=col, sticky="nsew", padx=5)
        parent.columnconfigure(col, weight=1)
        
        ttk.Label(frame, text="Tempo (ms)", font=("Arial", 9, "bold")).grid(row=0, column=0, padx=2, pady=2)
        ttk.Label(frame, text="Eletrodo", font=("Arial", 9, "bold")).grid(row=0, column=1, padx=2, pady=2)
        ttk.Label(frame, text="Ação", font=("Arial", 9, "bold")).grid(row=0, column=2, padx=2, pady=2)
        
        for i in range(15):
            t_var = tk.StringVar()
            t_var.trace_add("write", self.marcar_como_nao_enviado)
            t_entry = ttk.Entry(frame, textvariable=t_var, width=10)
            t_entry.grid(row=i+1, column=0, padx=2, pady=2)
            
            el_var = tk.StringVar()
            el_var.trace_add("write", self.marcar_como_nao_enviado)
            el_combo = ttk.Combobox(frame, textvariable=el_var, values=LISTA_ELETRODOS, width=15, state="readonly")
            el_combo.grid(row=i+1, column=1, padx=2, pady=2)
            el_combo.bind("<<ComboboxSelected>>", self.marcar_como_nao_enviado)
            
            btn_estado = tk.Button(frame, text="OFF", bg="#FF9999", fg="black", activebackground="#FF7777", width=6, relief="groove", font=("Arial", 8, "bold"), cursor="hand2")
            btn_estado.config(command=lambda b=btn_estado: self.toggle_estado(b))
            btn_estado.grid(row=i+1, column=2, padx=2, pady=2)
            
            lista_entries.append((t_var, el_combo, btn_estado))

    def criar_coluna_loop(self, parent, titulo, lista_entries, col):
        frame = ttk.LabelFrame(parent, text=titulo)
        frame.grid(row=0, column=col, sticky="nsew", padx=5)
        parent.columnconfigure(col, weight=1)
        
        frame_params = ttk.Frame(frame)
        frame_params.grid(row=0, column=0, columnspan=3, pady=(0, 6))
        
        ttk.Label(frame_params, text="Repetições (N):", font=("Arial", 9, "bold")).grid(row=0, column=0, padx=2)
        self.n_var = tk.StringVar(value="1")
        self.n_var.trace_add("write", self.marcar_como_nao_enviado)
        self.n_entry = ttk.Entry(frame_params, textvariable=self.n_var, width=8)
        self.n_entry.grid(row=0, column=1, padx=5)
        
        ttk.Label(frame, text="Tempo (ms)", font=("Arial", 9, "bold")).grid(row=2, column=0, padx=2, pady=2)
        ttk.Label(frame, text="Eletrodo", font=("Arial", 9, "bold")).grid(row=2, column=1, padx=2, pady=2)
        ttk.Label(frame, text="Ação", font=("Arial", 9, "bold")).grid(row=2, column=2, padx=2, pady=2)
        
        for i in range(15):
            t_var = tk.StringVar()
            t_var.trace_add("write", self.marcar_como_nao_enviado)
            t_entry = ttk.Entry(frame, textvariable=t_var, width=10)
            t_entry.grid(row=i+3, column=0, padx=2, pady=2)
            
            el_var = tk.StringVar()
            el_var.trace_add("write", self.marcar_como_nao_enviado)
            el_combo = ttk.Combobox(frame, textvariable=el_var, values=LISTA_ELETRODOS, width=15, state="readonly")
            el_combo.grid(row=i+3, column=1, padx=2, pady=2)
            el_combo.bind("<<ComboboxSelected>>", self.marcar_como_nao_enviado)
            
            btn_estado = tk.Button(frame, text="OFF", bg="#FF9999", fg="black", activebackground="#FF7777", width=6, relief="groove", font=("Arial", 8, "bold"), cursor="hand2")
            btn_estado.config(command=lambda b=btn_estado: self.toggle_estado(b))
            btn_estado.grid(row=i+3, column=2, padx=2, pady=2)
            
            lista_entries.append((t_var, el_combo, btn_estado))

    def log(self, msg):
        self.log_text.insert(tk.END, msg + "\n")
        self.log_text.see(tk.END)
        self.root.update_idletasks()

    def extrair_dados_coluna(self, lista_entries):
        eventos = []
        for t_var, el_combo, est_widget in lista_entries:
            t_str = t_var.get().strip()
            el = el_combo.get().strip()
            est = est_widget.cget("text") if hasattr(est_widget, "cget") else est_widget.get()
            
            if t_str and el and el in ELETRODOS_MAP:
                try:
                    t_ms = float(t_str)
                    canal = ELETRODOS_MAP[el]
                    estado_bin = 1 if est == "ON" else 0
                    eventos.append((t_ms, canal, estado_bin))
                except ValueError:
                    pass
        return eventos

    def obter_timeline_e_validar(self, exibir_popups=False):
        ev_f1 = self.extrair_dados_coluna(self.fase1_entries)
        ev_f2 = self.extrair_dados_coluna(self.fase2_entries)
        ev_f3 = self.extrair_dados_coluna(self.fase3_entries)
        
        try:
            n_val = int(self.n_var.get())
        except ValueError:
            if exibir_popups: messagebox.showerror("Erro", "Valor de N inválido.")
            return None
            
        timeline = montar_timeline(ev_f1, ev_f2, ev_f3, n_val)
        instrucoes = simular_instrucoes_fpga(timeline)
        
        if instrucoes > 1024:
            max_n = calcular_max_n(ev_f1, ev_f2, ev_f3)
            if exibir_popups:
                messagebox.showwarning("Aviso de Capacidade", f"⚠️ LIMITE EXCEDIDO!\n\nInstruções: {instrucoes}/1024.\nMax N possível: {max_n}")
            return None
        else:
            t_auto = max([t for t, _, _ in ev_f2], default=0.0)
            if exibir_popups:
                messagebox.showinfo("Sucesso", f"Sequência válida! Período do loop: {t_auto}ms. Instruções: {instrucoes}/1024.")
            return timeline

    def verificar_capacidade(self):
        self.obter_timeline_e_validar(exibir_popups=True)

    def obter_sinal_canal(self, canal_nome, timeline_ms, ramp_e7_ms=0.0):
        # Adiciona o tempo de rampa do E7 no tempo total do gráfico para não cortar a descida
        t_max_eventos = max(timeline_ms.keys()) if timeline_ms else 0.0
        tempo_total = t_max_eventos + (ramp_e7_ms if ramp_e7_ms > 0 else 0.0)

        dt = 0.01
        t = np.arange(0, tempo_total + dt, dt)
        sinal = np.zeros_like(t)

        reverse_eletrodos = {v: k for k, v in ELETRODOS_MAP.items()}
        transicoes = []
        for t_ms in sorted(timeline_ms.keys()):
            for canal_id, est in timeline_ms[t_ms].items():
                if reverse_eletrodos.get(canal_id) == canal_nome:
                    transicoes.append((t_ms, 3.3 if est == 1 else 0.0))

        if canal_nome == 'E7':
            val_atual = 0.0
            t_inicio_rampa = None
            v_inicio_rampa = 0.0

            for idx, time_pt in enumerate(t):
                # Processa comandos até o instante atual time_pt
                while transicoes and transicoes[0][0] <= time_pt:
                    t_ev, val_ev = transicoes.pop(0)
                    if val_ev == 3.3:
                        val_atual = 3.3
                        t_inicio_rampa = None
                    else:
                        # Comando OFF recebido: inicia a descida em rampa
                        if val_atual > 0:
                            t_inicio_rampa = t_ev
                            v_inicio_rampa = val_atual
                        else:
                            t_inicio_rampa = None

                # Calcula a descida linear de 3.3V até 0V durante o intervalo ramp_e7_ms
                if t_inicio_rampa is not None and ramp_e7_ms > 0:
                    delta_t = time_pt - t_inicio_rampa
                    if delta_t < ramp_e7_ms:
                        val_atual = v_inicio_rampa * (1.0 - delta_t / ramp_e7_ms)
                    else:
                        val_atual = 0.0
                        t_inicio_rampa = None

                sinal[idx] = val_atual
        else:
            val_atual = 0.0
            for idx, time_pt in enumerate(t):
                while transicoes and transicoes[0][0] <= time_pt:
                    _, val_atual = transicoes.pop(0)
                sinal[idx] = val_atual

        return t, sinal

    def visualizar_sequencia(self):
        timeline_ms = self.obter_timeline_e_validar(exibir_popups=False)
        if not timeline_ms:
            messagebox.showwarning("Aviso", "Sem sequência válida configurada.")
            return

        try:
            ramp_e7_ms = float(self.e7_ramp_var.get())
        except ValueError:
            ramp_e7_ms = 0.0

        canais = list(ELETRODOS_MAP.keys())
        fig, axes = plt.subplots(len(canais), 1, figsize=(13, 10), sharex=True, sharey=True)
        cores = plt.cm.tab10(np.linspace(0, 1, len(canais)))

        if len(canais) == 1: axes = [axes]

        for i, canal in enumerate(canais):
            t, sinal = self.obter_sinal_canal(canal, timeline_ms, ramp_e7_ms)
            axes[i].plot(t, sinal, color=cores[i], linewidth=2)
            axes[i].set_ylabel(canal, rotation=0, labelpad=45, fontweight='bold', color=cores[i], ha='right')
            axes[i].set_ylim(-0.5, 4.0)
            axes[i].set_yticks([0, 3.3])
            axes[i].set_yticklabels(['OFF', 'ON'])
            axes[i].grid(True, linestyle=':', alpha=0.6)

        axes[-1].set_xlabel('Tempo (ms)', fontsize=12, fontweight='bold')
        plt.suptitle('Manipulação dos Eletrodos (E7 com Rampa de Descida)', fontsize=14, fontweight='bold')
        plt.tight_layout()
        plt.show()

    def animar_sequencia(self):
        timeline_ms = self.obter_timeline_e_validar(exibir_popups=False)
        if not timeline_ms:
            messagebox.showwarning("Aviso", "Sem sequência válida configurada.")
            return

        try:
            duracao_s = float(self.duracao_anim_var.get())
            ramp_e7_ms = float(self.e7_ramp_var.get())
        except ValueError:
            messagebox.showerror("Erro", "Insira valores válidos para Duração e Rampa.")
            return

        eletrodos_anim = ['E1', 'E2', 'E3', 'E4', 'E5', 'E6', 'E7']
        t_max_eventos = max(timeline_ms.keys()) if timeline_ms else 0.0
        tempo_total = t_max_eventos + (ramp_e7_ms if ramp_e7_ms > 0 else 0.0)
        if tempo_total <= 0:
            tempo_total = 1.0

        sinais = {}
        for el in eletrodos_anim:
            t, sinal = self.obter_sinal_canal(el, timeline_ms, ramp_e7_ms)
            sinais[el] = (t, sinal)

        n_frames = 120
        intervalo_ms = max(10, int((duracao_s * 1000.0) / n_frames))

        fig, ax = plt.subplots(figsize=(11, 6))
        cores = plt.cm.tab10(np.linspace(0, 1, 8))[:7]

        ax.bar(eletrodos_anim, [3.3]*7, color='none', edgecolor='gray', linestyle='--', linewidth=1.5, width=0.6)
        bars = ax.bar(eletrodos_anim, [0.0]*7, color=cores, edgecolor='black', linewidth=1.2, width=0.6)

        ax.set_ylim(-0.5, 4.2)
        ax.set_yticks([0, 3.3])
        ax.set_yticklabels(['0.0 V (OFF)', '3.3 V (ON)'], fontweight='bold')
        ax.set_ylabel('Potencial (V)', fontsize=12, fontweight='bold')
        ax.set_xlabel('Eletrodos', fontsize=12, fontweight='bold')
        ax.grid(True, axis='y', linestyle=':', alpha=0.6)

        titulo = ax.set_title(f'Animação de Potencial nos Eletrodos | Tempo: 0.00 ms / {tempo_total:.2f} ms', fontsize=13, fontweight='bold')

        def update(frame):
            t_sim = (frame / (n_frames - 1)) * tempo_total
            for i, el in enumerate(eletrodos_anim):
                t_arr, sinal_arr = sinais[el]
                idx = np.searchsorted(t_arr, t_sim)
                if idx >= len(sinal_arr): idx = len(sinal_arr) - 1
                val = sinal_arr[idx]

                bars[i].set_height(val)
                bars[i].set_alpha(1.0 if val > 0.05 else 0.25)
            
            titulo.set_text(f'Animação de Potencial nos Eletrodos | Tempo: {t_sim:.2f} ms / {tempo_total:.2f} ms')
            return list(bars) + [titulo]

        self.anim = FuncAnimation(fig, update, frames=n_frames, interval=intervalo_ms, blit=False, repeat=True)
        plt.tight_layout()
        plt.show()

    def inicializar_fpga(self):
        self.ssh_status.config(text="🟡 Inicializando...", foreground="orange")
        self.log("\n⏳ Inicializando FPGA...")
        
        def init_task():
            try:
                ssh = paramiko.SSHClient()
                ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
                ssh.connect(self.host_var.get(), 22, SSH_CONFIG['username'], self.pass_var.get(), timeout=5)
                
                comando = "/opt/redpitaya/bin/fpgautil -b red_pitaya_top.bit.bin"
                stdin, stdout, stderr = ssh.exec_command(comando)
                exit_status = stdout.channel.recv_exit_status()
                
                if exit_status == 0:
                    self.root.after(0, lambda: self.ssh_status.config(text="🟢 FPGA Inicializado", foreground="green"))
                    self.log("✅ FPGA inicializado com sucesso!")
                else:
                    self.root.after(0, lambda: self.ssh_status.config(text="🔴 Falha na Inicialização", foreground="red"))
                    self.log(f"❌ Erro ao inicializar. Código: {exit_status}")
                ssh.close()
            except Exception as e:
                self.root.after(0, lambda: self.ssh_status.config(text="🔴 Falha SSH", foreground="red"))
                self.log(f"❌ Erro SSH: {str(e)}")
                
        threading.Thread(target=init_task, daemon=True).start()

    def enviar_sequencia(self):
        timeline_ms = self.obter_timeline_e_validar(exibir_popups=False)
        if not timeline_ms:
            self.status_label.config(text="🔴 Envio Cancelado", foreground="red")
            return 
            
        try:
            ramp_e7_ms = float(self.e7_ramp_var.get())
        except ValueError:
            messagebox.showerror("Erro", "Tempo de Rampa do E7 inválido.")
            return

        self.marcar_como_enviado()
        
        SSH_CONFIG['host'] = self.host_var.get()
        SSH_CONFIG['password'] = self.pass_var.get()
        self.status_label.config(text="🟡 Executando...", foreground="orange")
        
        comandos = []
        for t_ms, pinos in timeline_ms.items():
            t_us = int(t_ms * 1000)
            for pin, est in pinos.items():
                comandos.append((t_us, est, pin))
                
        comandos.sort(key=lambda x: x[0])
        linhas_arquivo = [f"{t} {est} {pin}" for t, est, pin in comandos]
        conteudo = "\n".join(linhas_arquivo)
        
        def worker():
            try:
                ssh = paramiko.SSHClient()
                ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
                ssh.connect(SSH_CONFIG['host'], 22, SSH_CONFIG['username'], SSH_CONFIG['password'], timeout=5)
                
                with open("temp_stacking.txt", 'w') as f:
                    f.write(conteudo)
                
                sftp = ssh.open_sftp()
                sftp.put("temp_stacking.txt", SSH_CONFIG['remote_path'])
                sftp.close()
                os.remove("temp_stacking.txt")
                
                comando = f"python3 {SSH_CONFIG['script_path']} {SSH_CONFIG['remote_path']} {ramp_e7_ms};exit"
                self.log(f"\n🚀 Enviando para a Red Pitaya (Rampa E7 = {ramp_e7_ms} ms)...")
                
                channel = ssh.invoke_shell()
                channel.send(comando + '\n')
                
                while not channel.exit_status_ready():
                    if channel.recv_ready():
                        self.log(channel.recv(1024).decode('utf-8', errors='ignore').strip())
                while channel.recv_ready():
                    self.log(channel.recv(1024).decode('utf-8', errors='ignore').strip())
                
                self.log("\n✅ SEQUÊNCIA CARREGADA! FPGA travado esperando sinal de TRIGGER em DIO0_P.")
                ssh.close()
                self.root.after(0, lambda: self.status_label.config(text="🟢 Pronto (Aguardando Trigger)", foreground="green"))
                
            except Exception as e:
                self.log(f"\n❌ ERRO FATAL: {str(e)}")
                self.root.after(0, lambda: self.status_label.config(text="🔴 Erro de Envio", foreground="red"))
                
        threading.Thread(target=worker, daemon=True).start()

if __name__ == "__main__":
    root = tk.Tk()
    app = AppStacking(root)
    root.mainloop()