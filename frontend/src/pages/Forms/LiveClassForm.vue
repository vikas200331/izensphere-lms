<template>
	<FormShell :title="__('Create a Live Class')" size="xl" @close="close">
		<template #default>
			<div v-if="loadingBatch" class="p-4 text-base text-ink-gray-6">
				{{ __('Loading...') }}
			</div>
			<div v-else-if="refusal" class="p-4 text-base text-ink-gray-6">
				{{ refusal }}
			</div>
			<div v-else data-testid="live-class-fields" class="flex flex-col gap-4">
				<div class="grid grid-cols-1 md:grid-cols-2 gap-4">
					<div class="space-y-4">
						<FormControl
							type="text"
							v-model="liveClass.title"
							:label="__('Title')"
							:required="true"
						/>
						<FormControl
							v-model="liveClass.date"
							type="date"
							:label="isRecurring ? __('Start Date') : __('Date')"
							:required="true"
						/>
						<FormControl
							type="number"
							v-model="liveClass.duration"
							:label="__('Duration (in minutes)')"
							:required="true"
						/>
					</div>
					<div class="space-y-4">
						<Tooltip
							:text="
								__(
									'Time must be in 24 hour format (HH:mm). Example 11:30 or 22:00'
								)
							"
						>
							<FormControl
								v-model="liveClass.time"
								type="time"
								:label="__('Time')"
								:required="true"
							/>
						</Tooltip>

						<Combobox
							:modelValue="liveClass.timezone"
							:options="getTimezoneOptions()"
							:label="__('Timezone')"
							:required="true"
							@update:modelValue="(value) => (liveClass.timezone = value)"
						/>
						<FormControl
							v-if="conferencingProvider === 'Zoom'"
							v-model="liveClass.auto_recording"
							type="select"
							:options="getRecordingOptions()"
							:label="__('Auto Recording')"
						/>
					</div>
				</div>
				<FormControl
					v-model="liveClass.description"
					type="textarea"
					:label="__('Description')"
				/>

				<!-- Recurrence Section -->
				<div class="border-t border-outline-gray-2 pt-4 space-y-4">
					<div class="grid grid-cols-1 md:grid-cols-2 gap-4">
						<FormControl
							v-model="liveClass.repeat_frequency"
							type="select"
							:options="repeatOptions"
							:label="__('Repeat')"
						/>
						<FormControl
							v-if="isRecurring"
							v-model="liveClass.recurrence_end_type"
							type="select"
							:options="endTypeOptions"
							:label="__('Ends')"
						/>
					</div>

					<div
						v-if="liveClass.repeat_frequency === 'Custom'"
						class="grid grid-cols-1 md:grid-cols-2 gap-4"
					>
						<FormControl
							v-model="liveClass.recurrence_interval"
							type="number"
							:label="__('Repeat Every')"
							:required="true"
						/>
						<FormControl
							v-model="liveClass.recurrence_unit"
							type="select"
							:options="unitOptions"
							:label="__('Recurrence Unit')"
						/>
					</div>

					<div v-if="showWeekdaySelector" class="space-y-1.5">
						<label class="block text-xs text-ink-gray-6">
							{{ __('Repeat On') }}
						</label>
						<div class="flex flex-wrap gap-2">
							<button
								v-for="day in weekdayOptions"
								:key="day.value"
								type="button"
								data-testid="recurrence-weekday"
								class="px-3 py-1.5 text-xs font-medium rounded-md border transition-colors"
								:class="
									selectedWeekdays.includes(day.value)
										? 'bg-slate-900 text-white border-slate-900'
										: 'bg-white text-ink-gray-7 border-outline-gray-2 hover:border-outline-gray-4'
								"
								@click="toggleWeekday(day.value)"
							>
								{{ __(day.label) }}
							</button>
						</div>
					</div>

					<div
						v-if="isRecurring"
						class="grid grid-cols-1 md:grid-cols-2 gap-4"
					>
						<FormControl
							v-if="liveClass.recurrence_end_type === 'On Date'"
							v-model="liveClass.recurrence_end_date"
							type="date"
							:label="__('End Date')"
							:required="true"
						/>
						<FormControl
							v-else
							v-model="liveClass.recurrence_count"
							type="number"
							:label="__('Number of Occurrences')"
							:required="true"
						/>
					</div>

					<div
						v-if="isRecurring && previewDates.length"
						data-testid="recurrence-preview"
						class="rounded-lg border border-outline-gray-2 bg-surface-gray-1 p-3 text-xs text-ink-gray-7 space-y-1"
					>
						<div class="font-medium text-ink-gray-9">
							{{
								__('{0} sessions will be scheduled', [previewDates.length])
							}}
						</div>
						<div class="text-ink-gray-6">
							{{ previewSummary }}
						</div>
					</div>
				</div>
			</div>
		</template>
		<template #actions>
			<div
				v-if="!refusal && !loadingBatch"
				class="flex items-center justify-end"
			>
				<HeaderButton
					data-testid="live-class-save"
					:label="__('Save')"
					variant="solid"
					:loading="
						createLiveClass.loading || createGoogleMeetLiveClass.loading
					"
					@click="submitLiveClass()"
				/>
			</div>
		</template>
	</FormShell>
</template>
<script setup>
import {
	Combobox,
	createResource,
	getCachedListResource,
	Tooltip,
	FormControl,
	toast,
} from 'frappe-ui'
import { computed, reactive, ref, inject, onMounted, watch } from 'vue'
import { useRoute } from 'vue-router'
import { getTimezones, getUserTimezone } from '@/utils/'
import FormShell from '@/components/FormShell.vue'
import HeaderButton from '@/components/HeaderButton.vue'
import {
	batchRouteLocation,
	useBatchDetails,
} from '@/composables/useBatchForms'
import { useFormRoute } from '@/composables/useFormRoute'
import { submitResource } from '@/utils/resource'

const props = defineProps({
	batchName: {
		type: String,
		required: true,
	},
})

const user = inject('$user')
const dayjs = inject('$dayjs')
const route = useRoute()
const readOnlyMode = window.read_only_mode

// C2: close()'s pop branch restores the hash by itself; its deep-link branch
// replaces to this literal location, so the tab hash has to be carried here or
// a close lands on the bare path and silently resets the page to tab 0.
const { close } = useFormRoute(
	batchRouteLocation('BatchDetail', props.batchName, route.hash)
)

// Parent context a URL cannot carry: the conferencing provider and its account
// pick which endpoint a class is created through. Its own fetch, NOT the page's
// instance — see useBatchForms.ts for why sharing one is not available here.
const batch = useBatchDetails(() => props.batchName)

const loadingBatch = computed(() => !batch.data && batch.loading)

const conferencingProvider = computed(
	() => batch.data?.conferencing_provider || null
)

const isAdmin = computed(() =>
	Boolean(
		user.data?.is_moderator ||
			user.data?.is_evaluator ||
			user.data?.is_system_manager ||
			user.data?.is_instructor
	)
)

// Copied from LiveClass.vue's canCreateClass()/hasProviderAccount(), which gate
// the "Add" button. A URL does not go through a button.
//
// UX gate, not an authorization boundary — the server-side permission check in
// lms_batch.create_live_class is.
const hasProviderAccount = computed(() => {
	const data = batch.data
	if (data?.conferencing_provider === 'Zoom' && data?.zoom_account) return true
	if (
		data?.conferencing_provider === 'Google Meet' &&
		data?.google_meet_account
	)
		return true
	return false
})

const refusal = computed(() => {
	if (readOnlyMode) return __('This site is in read-only mode.')
	if (!isAdmin.value)
		return __('You are not permitted to create a live class for this batch.')
	if (!hasProviderAccount.value)
		return __(
			'Please select a conferencing provider and add an account to the batch to create live classes.'
		)
	return null
})

const generateSubmissionToken = () => {
	if (typeof crypto !== 'undefined' && crypto.randomUUID) {
		return crypto.randomUUID()
	}
	return `lc-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`
}

const liveClass = reactive({
	title: '',
	description: '',
	date: '',
	time: '',
	duration: '',
	timezone: '',
	auto_recording: 'No Recording',
	batch: props.batchName,
	host: user.data?.name,
	repeat_frequency: 'Does not repeat',
	recurrence_interval: 1,
	recurrence_unit: 'Week',
	recurrence_weekdays: '',
	recurrence_end_type: 'On Date',
	recurrence_end_date: '',
	recurrence_count: 4,
	submission_token: generateSubmissionToken(),
})

const selectedWeekdays = ref([])
const isSubmitting = ref(false)

const repeatOptions = [
	{ label: 'Does not repeat', value: 'Does not repeat' },
	{ label: 'Daily', value: 'Daily' },
	{ label: 'Weekly', value: 'Weekly' },
	{ label: 'Biweekly', value: 'Biweekly' },
	{ label: 'Monthly', value: 'Monthly' },
	{ label: 'Custom', value: 'Custom' },
]

const endTypeOptions = [
	{ label: 'On Date', value: 'On Date' },
	{ label: 'After Occurrences', value: 'After Occurrences' },
]

const unitOptions = [
	{ label: 'Day', value: 'Day' },
	{ label: 'Week', value: 'Week' },
	{ label: 'Month', value: 'Month' },
]

const weekdayOptions = [
	{ label: 'Mon', value: 'MO', idx: 1 },
	{ label: 'Tue', value: 'TU', idx: 2 },
	{ label: 'Wed', value: 'WE', idx: 3 },
	{ label: 'Thu', value: 'TH', idx: 4 },
	{ label: 'Fri', value: 'FR', idx: 5 },
	{ label: 'Sat', value: 'SA', idx: 6 },
	{ label: 'Sun', value: 'SU', idx: 0 },
]

const isRecurring = computed(
	() =>
		Boolean(liveClass.repeat_frequency) &&
		liveClass.repeat_frequency !== 'Does not repeat'
)

const showWeekdaySelector = computed(() => {
	if (!isRecurring.value) return false
	return (
		liveClass.repeat_frequency === 'Weekly' ||
		liveClass.repeat_frequency === 'Biweekly' ||
		(liveClass.repeat_frequency === 'Custom' &&
			liveClass.recurrence_unit === 'Week')
	)
})

const toggleWeekday = (code) => {
	if (selectedWeekdays.value.includes(code)) {
		if (selectedWeekdays.value.length > 1) {
			selectedWeekdays.value = selectedWeekdays.value.filter((d) => d !== code)
		}
	} else {
		selectedWeekdays.value = [...selectedWeekdays.value, code]
	}
	liveClass.recurrence_weekdays = selectedWeekdays.value.join(',')
}

watch(
	() => liveClass.date,
	(newDate) => {
		if (!newDate) return
		const parsed = new Date(`${newDate}T00:00:00`)
		if (Number.isNaN(parsed.getTime())) return
		const jsDay = parsed.getDay() // 0=Sun..6=Sat
		const match = weekdayOptions.find((d) => d.idx === jsDay)
		if (match && selectedWeekdays.value.length === 0) {
			selectedWeekdays.value = [match.value]
			liveClass.recurrence_weekdays = match.value
		}
	}
)

const previewDates = computed(() => {
	if (!isRecurring.value || !liveClass.date) return []
	const start = new Date(`${liveClass.date}T00:00:00`)
	if (Number.isNaN(start.getTime())) return []

	const endType = liveClass.recurrence_end_type || 'On Date'
	const maxCount =
		endType === 'After Occurrences'
			? Math.min(Math.max(Number(liveClass.recurrence_count) || 0, 0), 100)
			: 100
	const endDate =
		endType === 'On Date' && liveClass.recurrence_end_date
			? new Date(`${liveClass.recurrence_end_date}T00:00:00`)
			: null

	if (endType === 'On Date' && (!endDate || endDate < start)) return []
	if (endType === 'After Occurrences' && maxCount < 1) return []

	const freq = liveClass.repeat_frequency
	const interval =
		freq === 'Custom'
			? Math.max(Number(liveClass.recurrence_interval) || 1, 1)
			: freq === 'Biweekly'
				? 2
				: 1
	const unit =
		freq === 'Daily'
			? 'Day'
			: freq === 'Monthly'
				? 'Month'
				: freq === 'Custom'
					? liveClass.recurrence_unit || 'Week'
					: 'Week'

	const results = []
	const canAdd = (d) => {
		if (results.length >= 100) return false
		if (endType === 'On Date') return d <= endDate
		return results.length < maxCount
	}
	const fmt = (d) => d.toISOString().slice(0, 10)

	if (unit === 'Day') {
		const cur = new Date(start)
		while (canAdd(cur)) {
			results.push(fmt(cur))
			cur.setDate(cur.getDate() + interval)
		}
	} else if (unit === 'Week') {
		const dayOrder = ['MO', 'TU', 'WE', 'TH', 'FR', 'SA', 'SU']
		const active = selectedWeekdays.value.length
			? dayOrder.filter((c) => selectedWeekdays.value.includes(c))
			: [weekdayOptions.find((w) => w.idx === start.getDay())?.value || 'MO']
		const startOffset = (start.getDay() + 6) % 7 // Mon=0..Sun=6
		const weekMonday = new Date(start)
		weekMonday.setDate(weekMonday.getDate() - startOffset)

		let weekIdx = 0
		while (weekIdx < 520) {
			const ws = new Date(weekMonday)
			ws.setDate(ws.getDate() + weekIdx * interval * 7)
			if (endType === 'On Date' && ws > endDate) break
			if (endType === 'After Occurrences' && results.length >= maxCount) break
			for (const code of active) {
				const offset = dayOrder.indexOf(code)
				const cand = new Date(ws)
				cand.setDate(cand.getDate() + offset)
				if (cand < start) continue
				if (!canAdd(cand)) break
				results.push(fmt(cand))
			}
			weekIdx++
		}
	} else if (unit === 'Month') {
		const anchorDay = start.getDate()
		let m = 0
		while (m < 120) {
			const targetMonthIdx = start.getMonth() + m * interval
			const year = start.getFullYear() + Math.floor(targetMonthIdx / 12)
			const month = ((targetMonthIdx % 12) + 12) % 12
			const lastDay = new Date(year, month + 1, 0).getDate()
			const cand = new Date(year, month, Math.min(anchorDay, lastDay))
			if (!canAdd(cand)) break
			results.push(fmt(cand))
			m++
		}
	}

	return results
})

const previewSummary = computed(() => {
	const dates = previewDates.value
	if (!dates.length) return ''
	if (dates.length <= 4) return dates.join(', ')
	return `${dates.slice(0, 3).join(', ')} ... ${dates[dates.length - 1]}`
})

onMounted(() => {
	liveClass.timezone = getUserTimezone()
})

const getTimezoneOptions = () => {
	return getTimezones().map((timezone) => {
		return {
			label: timezone,
			value: timezone,
		}
	})
}

const getRecordingOptions = () => {
	return [
		{
			label: 'No Recording',
			value: 'No Recording',
		},
		{
			label: 'Local',
			value: 'Local',
		},
		{
			label: 'Cloud',
			value: 'Cloud',
		},
	]
}

const createLiveClass = createResource({
	url: 'lms.lms.doctype.lms_batch.lms_batch.create_live_class',
	makeParams(values) {
		return {
			doctype: 'LMS Live Class',
			batch_name: values.batch,
			zoom_account: batch.data?.zoom_account,
			...values,
		}
	},
})

const createGoogleMeetLiveClass = createResource({
	url: 'lms.lms.doctype.lms_batch.lms_batch.create_google_meet_live_class',
	makeParams(values) {
		return {
			batch_name: values.batch,
			google_meet_account: batch.data?.google_meet_account,
			...values,
		}
	},
})

// C4: the `reloadLiveClasses` defineModel is gone with the modal, so the tab's
// list is refreshed by name instead. A lookup, NOT createListResource — a
// constructor here would win the cache and hand LiveClass.vue an instance with
// this file's (absent) filters/fields, because createListResource discards the
// second caller's options. Null when the tab is not mounted (deep link), which
// is correct: it fetches on mount anyway. Mirrors stores/notifications.js:35.
const reloadLiveClassList = () => {
	getCachedListResource(['liveClasses', props.batchName])?.reload()
}

const submitLiveClass = () => {
	if (refusal.value || isSubmitting.value) return
	isSubmitting.value = true
	liveClass.recurrence_weekdays = selectedWeekdays.value.join(',')
	const resource =
		conferencingProvider.value === 'Google Meet'
			? createGoogleMeetLiveClass
			: createLiveClass
	return submitResource(resource, liveClass, {
		// NOTE: carried over verbatim — the return value is discarded, so
		// validateFormFields() has never actually blocked a submit. Fixing it
		// is a behaviour change, so it is not folded into this conversion.
		validate() {
			validateFormFields()
		},
		onSuccess(res) {
			isSubmitting.value = false
			liveClass.submission_token = generateSubmissionToken()
			if (res?.count && res.count > 1) {
				toast.success(__('{0} recurring live classes scheduled.', [res.count]))
			}
			reloadLiveClassList()
			close()
		},
		onError(err) {
			isSubmitting.value = false
			toast.error(err.messages?.[0] || err)
			console.error(err)
		},
	})
}

const validateFormFields = () => {
	if (!liveClass.title) {
		return __('Please enter a title.')
	}
	if (!liveClass.date) {
		return __('Please select a date.')
	}
	if (!liveClass.time) {
		return __('Please select a time.')
	}
	if (!liveClass.timezone) {
		return __('Please select a timezone.')
	}
	if (!valideTime()) {
		return __('Please enter a valid time in the format HH:mm.')
	}
	const liveClassDateTime = dayjs(`${liveClass.date}T${liveClass.time}`).tz(
		liveClass.timezone,
		true
	)
	if (
		liveClassDateTime.isSameOrBefore(
			dayjs().tz(liveClass.timezone, false),
			'minute'
		)
	) {
		return __('Please select a future date and time.')
	}
	if (!liveClass.duration) {
		return __('Please select a duration.')
	}
}

const valideTime = () => {
	let time = liveClass.time.split(':')
	if (time.length != 2) {
		return false
	}
	if (time[0] < 0 || time[0] > 23) {
		return false
	}
	if (time[1] < 0 || time[1] > 59) {
		return false
	}
	return true
}
</script>
