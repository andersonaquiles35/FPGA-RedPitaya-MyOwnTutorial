import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext
import paramiko
import os
import threading
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

# ==========================================================
# Configuração SSH
# ==========================================================
SSH_CONFIG = {
    'host': 'rp-f0d214.local',
    'port': 22,
    'username': 'root',
    'password': 'root',
    'remote_path': '/root/config_eletrodos.txt',
    'script_path': '/root/gravador_memoria.py /root/config_eletrodos.txt'
}

# ==========================================================
# Mapeamento de eletrodos para canais
# ==========================================================
ELETRODO_PARA_CANAL = {
    'E1': 1,
    'E2': 2,
    'E3': 3,
    'E4': 4,
    'E5': 5,
    'E6': 6
}

# ==========================================================
# Função que conecta via SSH e envia configuração
# ==========================================================
def rodar_experimento(eletrodos, log_callback=None):
    """Envia configuração via SSH e executa no servidor"""
    
    def log(msg):
        if log_callback:
            log_callback(msg)
        print(msg)
    
    log("===== CONECTANDO AO SERVIDOR =====")
    log(f"Host: {SSH_CONFIG['host']}")
    
    try:
        ssh = paramiko.SSHClient()
        ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        
        ssh.connect(
            hostname=SSH_CONFIG['host'],
            port=SSH_CONFIG['port'],
            username=SSH_CONFIG['username'],
            password=SSH_CONFIG['password'],
            timeout=10
        )
        
        log("✅ Conexão SSH estabelecida!")
        
        # Converter dados dos eletrodos para lista de comandos
        comandos = []
        
        for nome_eletrodo, eventos in eletrodos.items():
            if nome_eletrodo not in ELETRODO_PARA_CANAL:
                log(f"⚠️ Eletrodo {nome_eletrodo} não mapeado, ignorando...")
                continue
                
            canal = ELETRODO_PARA_CANAL[nome_eletrodo]
            
            for tempo, estado in sorted(eventos.items()):
                operacao = 1 if estado else 0
                comandos.append((float(tempo), operacao, canal))
        
        # Ordenar todos os comandos por tempo
        comandos.sort(key=lambda x: x[0])
        
        # Gerar arquivo no formato do programa C
        linhas = []
        for tempo, operacao, canal in comandos:
            # Converte para microsegundos (assumindo que a interface usa ms)
            tempo_us = int(tempo)
            linhas.append(f"{tempo_us} {operacao} {canal}")
        
        conteudo_arquivo = "\n".join(linhas)
        
        log("\n===== CONFIGURAÇÃO ENVIADA =====")
        log("Formato: tempo(us) operacao(0/1) canal(0-5)")
        log(conteudo_arquivo)
        
        # Salvar arquivo temporário local
        temp_file = "temp_config.txt"
        with open(temp_file, 'w') as f:
            f.write(conteudo_arquivo)
        
        # Enviar via SFTP
        sftp = ssh.open_sftp()
        sftp.put(temp_file, SSH_CONFIG['remote_path'])
        sftp.close()
        
        log(f"\n📁 Arquivo enviado para {SSH_CONFIG['remote_path']}")
        
        os.remove(temp_file)
        
        # Executar o programa C
        comando = f"python3 {SSH_CONFIG['script_path']};exit"
        log(f"\n🚀 Executando: {comando}")
        
        channel = ssh.invoke_shell()
        channel.send(comando + '\n')
        
        log("\n===== SAÍDA DO SERVIDOR =====")
        while not channel.exit_status_ready():
            if channel.recv_ready():
                output = channel.recv(1024).decode('utf-8', errors='ignore')
                log(output)
            if channel.recv_stderr_ready():
                error = channel.recv_stderr(1024).decode('utf-8', errors='ignore')
                log(f"ERRO: {error}")
        
        while channel.recv_ready():
            output = channel.recv(1024).decode('utf-8', errors='ignore')
            log(output)
        
        log("\n✅ Experimento concluído!")
        
        ssh.close()
        
        if log_callback:
            log_callback("✅ EXPERIMENTO CONCLUÍDO COM SUCESSO!")
        
    except Exception as e:
        log(f"\n❌ ERRO: {str(e)}")
        if log_callback:
            log_callback(f"❌ FALHA: {str(e)}")

# ==========================================================
# Aplicação Principal
# ==========================================================
class Aplicacao:
    def __init__(self, root):
        self.root = root
        self.root.title("Controle de Eletrodos - Red Pitaya")
        self.root.geometry("1400x800")
        
        self.eletrodos_entries = {}
        self.criar_interface()
    
    def criar_interface(self):
        main_container = ttk.Frame(self.root)
        main_container.pack(fill="both", expand=True, padx=10, pady=10)
        
        # TOPO: Configuração SSH
        self.criar_config_ssh(main_container)
        
        # MEIO: Eletrodos
        frame_meio = ttk.Frame(main_container)
        frame_meio.pack(fill="x", pady=10)
        
        self.criar_todos_eletrodos(frame_meio)
        
        # BOTÕES
        frame_botoes = ttk.Frame(main_container)
        frame_botoes.pack(fill="x", pady=5)
        
        ttk.Button(
            frame_botoes,
            text="Plotar Gráfico",
            command=self.plotar_grafico,
            width=20
        ).pack(side="left", padx=5)
        
        ttk.Button(
            frame_botoes,
            text="Visualizar Comandos",
            command=self.visualizar_comandos,
            width=20
        ).pack(side="left", padx=5)
        
        ttk.Button(
            frame_botoes,
            text="ENVIAR E EXECUTAR",
            command=self.iniciar_experimento,
            width=20
        ).pack(side="left", padx=5)
        
        ttk.Button(
            frame_botoes,
            text="Limpar Tudo",
            command=self.limpar_tudo,
            width=15
        ).pack(side="left", padx=5)
        
        # Status label
        self.status_label = ttk.Label(
            frame_botoes, 
            text="⚪ Aguardando", 
            foreground="black",
            font=("Arial", 9, "bold")
        )
        self.status_label.pack(side="right", padx=20)
        
        # ÁREA PRINCIPAL: Gráfico + Log
        frame_inferior = ttk.Frame(main_container)
        frame_inferior.pack(fill="both", expand=True)
        
        # Gráfico
        frame_grafico = ttk.LabelFrame(frame_inferior, text="📊 Visualização dos Eletrodos")
        frame_grafico.pack(side="left", fill="both", expand=True)
        
        self.fig = Figure(figsize=(8, 5))
        self.ax = self.fig.add_subplot(111)
        self.canvas = FigureCanvasTkAgg(self.fig, master=frame_grafico)
        self.canvas.get_tk_widget().pack(fill="both", expand=True, padx=5, pady=5)
        
        # Log
        frame_log = ttk.LabelFrame(frame_inferior, text="📋 Log de Execução")
        frame_log.pack(side="right", fill="both", expand=True, padx=(5, 0))
        
        self.log_text = scrolledtext.ScrolledText(
            frame_log,
            width=40,
            height=20,
            font=("Courier", 9)
        )
        self.log_text.pack(fill="both", expand=True, padx=5, pady=5)
    
    def criar_config_ssh(self, parent):
        """Frame para configuração da conexão SSH"""
        frame_ssh = ttk.LabelFrame(parent, text="🔌 Configuração SSH")
        frame_ssh.pack(fill="x", pady=(0, 10))
        
        # Linha 1: Host e Porta
        ttk.Label(frame_ssh, text="Host:").grid(row=0, column=0, sticky="w", padx=5, pady=2)
        self.host_entry = ttk.Entry(frame_ssh, width=25)
        self.host_entry.grid(row=0, column=1, padx=5, pady=2)
        self.host_entry.insert(0, SSH_CONFIG['host'])
        
        ttk.Label(frame_ssh, text="Porta:").grid(row=0, column=2, sticky="w", padx=5, pady=2)
        self.port_entry = ttk.Entry(frame_ssh, width=8)
        self.port_entry.grid(row=0, column=3, padx=5, pady=2)
        self.port_entry.insert(0, str(SSH_CONFIG['port']))
        
        # Linha 2: Usuário e Senha
        ttk.Label(frame_ssh, text="Usuário:").grid(row=1, column=0, sticky="w", padx=5, pady=2)
        self.user_entry = ttk.Entry(frame_ssh, width=25)
        self.user_entry.grid(row=1, column=1, padx=5, pady=2)
        self.user_entry.insert(0, SSH_CONFIG['username'])
        
        ttk.Label(frame_ssh, text="Senha:").grid(row=1, column=2, sticky="w", padx=5, pady=2)
        self.pass_entry = ttk.Entry(frame_ssh, width=25, show="*")
        self.pass_entry.grid(row=1, column=3, padx=5, pady=2)
        self.pass_entry.insert(0, SSH_CONFIG['password'])
        
        # Linha 3: Botão e Status
        frame_bottom = ttk.Frame(frame_ssh)
        frame_bottom.grid(row=2, column=0, columnspan=4, sticky="ew", pady=10)
        
        ttk.Button(
            frame_bottom,
            text="🔍 Testar Conexão",
            command=self.testar_conexao
        ).pack(side="left", padx=5)
        
        self.ssh_status = ttk.Label(
            frame_bottom,
            text="⚪ Não testada",
            foreground="gray",
            font=("Arial", 9, "bold")
        )
        self.ssh_status.pack(side="right", padx=20)
    
    def criar_todos_eletrodos(self, parent):
        """Mostra todos os eletrodos lado a lado"""
        frame_eletrodos = ttk.LabelFrame(parent, text="⚡ Configuração dos Eletrodos")
        frame_eletrodos.pack(side="left", fill="both", expand=True, padx=(0, 10))
        
        canvas_frame = ttk.Frame(frame_eletrodos)
        canvas_frame.pack(fill="both", expand=True, padx=5, pady=5)
        
        for i in range(1, 7):
            nome = f"E{i}"
            canal = ELETRODO_PARA_CANAL[nome]
            
            frame_eletrodo = ttk.LabelFrame(canvas_frame, text=f"{nome}")
            frame_eletrodo.pack(side="left", fill="y", padx=3, pady=5)
            
            ttk.Label(frame_eletrodo, text="Tempo(us)", font=("Arial", 8, "bold")).grid(
                row=0, column=0, padx=2, pady=2
            )
            ttk.Label(frame_eletrodo, text="Estado", font=("Arial", 8, "bold")).grid(
                row=0, column=1, padx=2, pady=2
            )
            
            tabela = []
            for linha in range(5):
                tempo = ttk.Entry(frame_eletrodo, width=8)
                tempo.grid(row=linha + 1, column=0, padx=2, pady=2)
                
                estado = ttk.Combobox(frame_eletrodo, width=7, values=["OFF", "ON"])
                estado.set("OFF")
                estado.grid(row=linha + 1, column=1, padx=2, pady=2)
                
                tabela.append((tempo, estado))
            
            self.eletrodos_entries[nome] = tabela
    
    def log_message(self, msg):
        """Adiciona mensagem ao log"""
        self.log_text.insert(tk.END, msg + "\n")
        self.log_text.see(tk.END)
        self.root.update_idletasks()
    
    def testar_conexao(self):
        """Testa a conexão SSH"""
        self.ssh_status.config(text="🟡 Testando...", foreground="orange")
        
        def testar():
            try:
                ssh = paramiko.SSHClient()
                ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
                
                ssh.connect(
                    hostname=self.host_entry.get(),
                    port=int(self.port_entry.get()),
                    username=self.user_entry.get(),
                    password=self.pass_entry.get(),
                    timeout=5
                )
                
                ssh.close()
                self.root.after(0, lambda: self.ssh_status.config(
                    text="🟢 Conectado", foreground="green"
                ))
                
                SSH_CONFIG['host'] = self.host_entry.get()
                SSH_CONFIG['port'] = int(self.port_entry.get())
                SSH_CONFIG['username'] = self.user_entry.get()
                SSH_CONFIG['password'] = self.pass_entry.get()
                
            except Exception as e:
                self.root.after(0, lambda: self.ssh_status.config(
                    text=f"🔴 Falha: {str(e)[:30]}", foreground="red"
                ))
        
        threading.Thread(target=testar, daemon=True).start()
    
    def obter_eletrodos(self):
        """Obtém configuração dos eletrodos"""
        resultado = {}
        for nome, tabela in self.eletrodos_entries.items():
            dicionario = {}
            for tempo_entry, estado_box in tabela:
                tempo_txt = tempo_entry.get()
                if tempo_txt == "":
                    continue
                try:
                    tempo = float(tempo_txt)
                    estado = (estado_box.get() == "ON")
                    dicionario[tempo] = estado
                except ValueError:
                    continue
            resultado[nome] = dicionario
        return resultado
    
    def obter_comandos_ordenados(self):
        """Obtém comandos ordenados por tempo no formato do programa C"""
        eletrodos = self.obter_eletrodos()
        
        comandos = []
        for nome_eletrodo, eventos in eletrodos.items():
            if nome_eletrodo not in ELETRODO_PARA_CANAL:
                continue
                
            canal = ELETRODO_PARA_CANAL[nome_eletrodo]
            
            for tempo, estado in sorted(eventos.items()):
                operacao = 1 if estado else 0
                tempo_us = int(float(tempo))
                comandos.append((tempo_us, operacao, canal))
        
        # Ordenar por tempo
        comandos.sort(key=lambda x: x[0])
        return comandos
    
    def visualizar_comandos(self):
        try:
            comandos = self.obter_comandos_ordenados()
            
            if not comandos:
                messagebox.showinfo("Info", "Nenhum comando configurado!")
                return
            
            # Criar janela de visualização
            janela = tk.Toplevel(self.root)
            janela.title("Comandos que serão enviados")
            janela.geometry("500x400")
            
            texto = scrolledtext.ScrolledText(janela, font=("Courier", 10))
            texto.pack(fill="both", expand=True, padx=10, pady=10)
            
            texto.insert(tk.END, "Formato: tempo(us) operacao(0/1) canal(0-5)\n")
            texto.insert(tk.END, "=" * 50 + "\n\n")
            
            # Mapeamento inverso: canal -> nome do eletrodo
            canal_para_eletrodo = {v: k for k, v in ELETRODO_PARA_CANAL.items()}
            
            for tempo, operacao, canal in comandos:
                nome_eletrodo = canal_para_eletrodo.get(canal, f"CANAL{canal}")
                estado_str = "LIGA " if operacao == 1 else "DESLIGA"
                texto.insert(tk.END, f"{tempo:6d} {operacao} {canal}   # {nome_eletrodo} {estado_str} em t={tempo}us\n")
            
        except Exception as erro:
            messagebox.showerror("Erro", str(erro))    
            
    def plotar_grafico(self):
        try:
            eletrodos = self.obter_eletrodos()
            self.ax.clear()

            # Cores para todos os canais
            cores_por_canal = {
                1: '#FFD700',  # Amarelo - DIO0 (E1)
                2: '#FF4444',  # Vermelho - DIO2 (E3)
                3: '#9900CC',   # Roxo - DIO5 (E6)
                4: '#FF8800',  # Laranja - DIO4 (E5)
                5: '#0066FF'  # Azul - DIO1 (E2)
            }

            # Definir a ordem de plotagem
            # Quanto MAIOR o número, MAIS POR CIMA fica
            ordem_plotagem = {
                'E1': 6,   # Mais por cima
                'E2': 5,
                'E3': 4,
                'E4': 3,
                'E5': 2,
                'E6': 1    # Mais por baixo
            }
            
            # Ordenar eletrodos pela ordem de plotagem (menor para maior = debaixo para cima)
            eletrodos_ordenados = sorted(
                eletrodos.items(),
                key=lambda x: ordem_plotagem.get(x[0], 0)
            )
            
            for nome, eventos in eletrodos_ordenados:
                if len(eventos) == 0:
                    continue
                
                canal = ELETRODO_PARA_CANAL.get(nome, -1)
                
                tempos = sorted(eventos.keys())
                tensoes = [3.3 if eventos[t] else 0 for t in tempos]
                
                self.ax.step(
                    tempos, tensoes, where="post",
                    label=f"{nome}", 
                    color=cores_por_canal.get(canal, '#000000'),
                    linewidth=2,  
                    alpha=0.8
                )
            
            self.ax.set_xlabel("Tempo (us)", fontsize=10)
            self.ax.set_ylabel("Estado", fontsize=10)
            self.ax.set_yticks([0, 3.3])
            self.ax.set_yticklabels(["OFF", "ON"])
            self.ax.set_ylim(-0.5, 3.8)
            self.ax.legend(loc='upper right')
            self.ax.grid(True, alpha=0.3)
            
            self.fig.tight_layout()
            self.canvas.draw()
            
        except Exception as erro:
            messagebox.showerror("Erro", str(erro))
    
    def limpar_tudo(self):
        """Limpa todas as configurações"""
        for tabela in self.eletrodos_entries.values():
            for tempo_entry, estado_box in tabela:
                tempo_entry.delete(0, tk.END)
                estado_box.set("OFF")
        
        self.log_text.delete(1.0, tk.END)
        self.status_label.config(text="⚪ Aguardando", foreground="black")
        self.log_message("🧹 Configurações limpas!")
    
    def iniciar_experimento(self):
        """Inicia o experimento em thread separada"""
        try:
            eletrodos = self.obter_eletrodos()
            
            SSH_CONFIG['host'] = self.host_entry.get()
            SSH_CONFIG['port'] = int(self.port_entry.get())
            SSH_CONFIG['username'] = self.user_entry.get()
            SSH_CONFIG['password'] = self.pass_entry.get()
            
            self.log_text.delete(1.0, tk.END)
            self.status_label.config(text="🟡 Executando...", foreground="orange")
            
            thread = threading.Thread(
                target=rodar_experimento,
                args=(eletrodos, self.log_message),
                daemon=True
            )
            thread.start()
            
            def verificar_thread():
                if thread.is_alive():
                    self.root.after(100, verificar_thread)
                else:
                    self.status_label.config(text="⚪ Aguardando", foreground="black")
            
            self.root.after(100, verificar_thread)
            
        except Exception as erro:
            messagebox.showerror("Erro", str(erro))
            self.status_label.config(text="🔴 Erro", foreground="red")

# ==========================================================
# Execução
# ==========================================================
if __name__ == "__main__":
    root = tk.Tk()
    app = Aplicacao(root)
    root.mainloop()