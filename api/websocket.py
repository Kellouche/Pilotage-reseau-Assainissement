"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-04-20
Date de modification : 2026-11-08
Objet : Gestionnaire WebSocket temps réel pour la progression des calculs SWMM
================================================================================
"""

# Gestionnaire WebSocket pour synchronisation temps réel

import logging
from typing import List

from fastapi import WebSocket

logger = logging.getLogger(__name__)

class ConnectionManager:
    def __init__(self):
        self.active_connections: List[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        self.active_connections.append(websocket)
        logger.info(f"WebSocket client connected. Total clients: {len(self.active_connections)}")

    def disconnect(self, websocket: WebSocket):
        self.active_connections.remove(websocket)

    async def broadcast(self, message: str):
        """Diffuse un message à tous les clients WebSocket connectés."""
        logger.info(f"Broadcasting to {len(self.active_connections)} clients: {message}")
        disconnected_clients = []

        for connection in self.active_connections:
            try:
                await connection.send_text(message)
                logger.info(f"Message sent to client: {message[:50]}...")
            except Exception as e:
                logger.error(f"Error sending to client: {e}")
                disconnected_clients.append(connection)

        # Nettoyer les connexions défaillantes
        for client in disconnected_clients:
            try:
                self.disconnect(client)
            except ValueError:
                pass  # Client déjà déconnecté


manager = ConnectionManager()
