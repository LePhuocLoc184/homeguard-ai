import React, { useState, useEffect, useCallback } from 'react';
import { api } from './api/client';
import Header from './components/Header';
import HouseModeBar from './components/HouseModeBar';
import CameraManager from './components/CameraManager';
import FaceManager from './components/FaceManager';
import ScheduleManager from './components/ScheduleManager';
import TestSimulator from './components/TestSimulator';
import EventTimeline from './components/EventTimeline';
import AssistantChat from './components/AssistantChat';

export default function App() {
  const [activeTab, setActiveTab] = useState('simulator');
  const [status, setStatus] = useState(null);
  const [cameras, setCameras] = useState([]);
  const [updatingMode, setUpdatingMode] = useState(false);
  const [eventRefreshToken, setEventRefreshToken] = useState(0);
  const [error, setError] = useState('');

  const loadAll = useCallback(async () => {
    try {
      const [sys, cams] = await Promise.all([
        api.getStatus(),
        api.listCameras(),
      ]);
      setStatus(sys);
      setCameras(cams);
      setError('');
    } catch (err) {
      setError(err.message);
    }
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const handleModeChange = async (mode) => {
    setUpdatingMode(true);
    try {
      const updated = await api.setHouseMode(mode);
      setStatus(updated);
    } catch (err) {
      setError(err.message);
    } finally {
      setUpdatingMode(false);
    }
  };

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <Header
        status={status}
        activeTab={activeTab}
        onTabChange={setActiveTab}
      />

      <main className="mx-auto max-w-7xl space-y-6 px-4 py-6">
        {error && (
          <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-2.5 text-sm text-rose-300">
            Lỗi kết nối Backend: {error}
          </div>
        )}

        <HouseModeBar
          currentMode={status?.house_mode || 'away'}
          onChangeMode={handleModeChange}
          updating={updatingMode}
        />

        {activeTab === 'simulator' && (
          <TestSimulator
            cameras={cameras}
            onEventCreated={() => {
              setEventRefreshToken((n) => n + 1);
              loadAll();
            }}
          />
        )}

        {activeTab === 'assistant' && (
          <AssistantChat cameras={cameras} onModeConfirmed={loadAll} />
        )}

        {activeTab === 'cameras' && (
          <CameraManager cameras={cameras} onRefresh={loadAll} />
        )}

        {activeTab === 'faces' && (
          <FaceManager status={status} onStatusRefresh={loadAll} />
        )}

        {activeTab === 'schedules' && (
          <ScheduleManager status={status} onStatusRefresh={loadAll} />
        )}

        {activeTab === 'timeline' && (
          <EventTimeline
            cameras={cameras}
            refreshToken={eventRefreshToken}
          />
        )}
      </main>
    </div>
  );
}
